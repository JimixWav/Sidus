import json
import os
from types import SimpleNamespace

import pytest

from nebula import index
from nebula.adapters import xfer
from nebula.adapters.serum2 import Serum2Adapter
from nebula.adapters.xfer import Container

from test_fxp import make_fxp


def make_preset(name="x", product="Serum2", **meta) -> bytes:
    return xfer.build(Container({"presetName": name, "product": product, "tags": ["Mono"], **meta}, {"a": 1}))


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "Presets"
    files = {
        "Factory/Bass/Sub/BA - Deep.SerumPreset": make_preset("BA - Deep", presetAuthor="Caster", presetDescription="low"),
        "Factory/Template/Filter.SerumPreset": make_preset(product="Serum2FX"),
        "User/Claviers/Frogz.serumpreset": make_preset(),
        "EDM/PL Old.fxp": make_fxp(title=b"PL Old", author=b"someone"),
        "EDM/Broken.SerumPreset": b"XferJson\x00oops",
        "EDM/Effect.fxp": make_fxp(plugin=b"XfsY"),
        "EDM/._PL Old.fxp": b"finder metadata",
        "EDM/cover.png": b"png",
    }
    for relative, blob in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    db = index.connect(tmp_path / "data" / "nebula.db")
    adapter = Serum2Adapter(root)
    return SimpleNamespace(
        root=root,
        db=db,
        update=lambda **kw: index.update(db, adapter, **kw),
        rows=lambda: {r["name"]: dict(r) for r in db.execute("SELECT * FROM presets")},
    )


def test_first_run_fills_the_table(lib):
    summary = lib.update()
    rows = lib.rows()
    assert (summary.new, len(summary.ignored)) == (5, 1)
    assert set(rows) == {"BA - Deep", "Filter", "Frogz", "PL Old", "Broken"}
    deep = rows["BA - Deep"]
    assert (deep["pack"], deep["folder"], deep["author"], deep["description"]) == ("Factory", "Bass/Sub", "Caster", "low")
    assert (deep["category"], deep["category_raw"], deep["category_source"]) == ("bass", "BA", "name")
    assert json.loads(deep["tags"]) == ["Mono"]
    assert (rows["Frogz"]["category"], rows["Frogz"]["category_source"]) == ("keys", "folder")
    assert {name: row["status"] for name, row in rows.items()} == {
        "BA - Deep": "indexed",
        "Filter": "unsupported",
        "Frogz": "indexed",
        "PL Old": "indexed",  # played by Serum 1
        "Broken": "error",
    }
    assert "XferJson" in rows["Broken"]["status_reason"]
    assert "effect" in rows["Filter"]["status_reason"]
    assert rows["PL Old"]["author"] == "someone" and rows["PL Old"]["status_reason"] == ""


def test_the_library_is_not_modified(lib):
    def state():
        return {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in lib.root.rglob("*")}

    before = state()
    lib.update()
    lib.update(full=True)
    assert state() == before


def test_second_run_opens_nothing(lib, monkeypatch):
    lib.update()
    (lib.root / "EDM/Effect.fxp").unlink()  # ignored files have no row, so they are read every time
    monkeypatch.setattr(index, "_sha1", lambda path: pytest.fail(f"{path} was read again"))
    summary = lib.update()
    assert (summary.new, summary.updated, summary.unchanged, summary.missing) == (0, 0, 5, 0)


def test_a_modified_preset_is_read_again_and_keeps_its_id(lib):
    lib.update()
    before = lib.rows()["Frogz"]
    path = lib.root / "User/Claviers/Frogz.serumpreset"
    path.write_bytes(make_preset(presetAuthor="new author"))
    os.utime(path, ns=(1, 1))
    assert lib.update().updated == 1
    after = lib.rows()["Frogz"]
    assert after["id"] == before["id"] and after["sha1"] != before["sha1"] and after["author"] == "new author"


def test_reading_everything_again_does_not_use_up_ids(lib):
    lib.update()
    highest = max(row["id"] for row in lib.rows().values())
    lib.update(full=True)
    (lib.root / "EDM/LD New.fxp").write_bytes(make_fxp())
    lib.update()
    assert lib.rows()["LD New"]["id"] == highest + 1


def test_a_touched_preset_is_not_an_update(lib):
    lib.update()
    os.utime(lib.root / "User/Claviers/Frogz.serumpreset", ns=(1, 1))
    assert (lib.update().updated, lib.rows()["Frogz"]["mtime"]) == (0, 1)


def test_a_deleted_preset_goes_missing_then_comes_back(lib):
    lib.update()
    path = lib.root / "User/Claviers/Frogz.serumpreset"
    preset_id, blob, mtime = lib.rows()["Frogz"]["id"], path.read_bytes(), path.stat().st_mtime_ns
    path.unlink()
    assert lib.update().missing == 1
    assert lib.rows()["Frogz"]["status"] == "missing"
    assert lib.update().missing == 0  # only counted once
    path.write_bytes(blob)
    os.utime(path, ns=(mtime, mtime))
    lib.update()
    assert (lib.rows()["Frogz"]["id"], lib.rows()["Frogz"]["status"]) == (preset_id, "indexed")


@pytest.mark.parametrize("empty", [True, False])
def test_an_absent_library_changes_nothing(lib, empty):
    lib.update()
    before = lib.rows()
    lib.root.rename(lib.root.with_name("unplugged"))
    if empty:
        lib.root.mkdir()
    with pytest.raises(FileNotFoundError):
        lib.update()
    assert lib.rows() == before


@pytest.fixture
def serum1_root(tmp_path):
    folder = tmp_path / "Serum Presets" / "Leads"
    folder.mkdir(parents=True)
    (folder / "Alpha [GS].fxp").write_bytes(make_fxp(title=b"Alpha"))
    return folder.parent


def test_the_serum_1_library_is_a_pack_of_its_own(lib, serum1_root):
    lib.update()
    before = lib.rows()
    summary = index.update(lib.db, Serum2Adapter(lib.root, serum1_root))
    assert (summary.new, summary.unchanged, summary.missing) == (1, 5, 0)
    rows = lib.rows()
    alpha = rows.pop("Alpha [GS]")
    assert (alpha["pack"], alpha["folder"], alpha["category"], alpha["status"]) == ("Serum 1 Factory", "Leads", "lead", "indexed")
    assert rows == before


def test_one_empty_library_is_not_hidden_by_the_other(lib, serum1_root):
    adapter = Serum2Adapter(lib.root, serum1_root)
    index.update(lib.db, adapter)
    before = lib.rows()
    lib.root.rename(lib.root.with_name("unplugged"))
    lib.root.mkdir()
    with pytest.raises(FileNotFoundError):
        index.update(lib.db, adapter)
    assert lib.rows() == before


def test_an_unreadable_folder_stops_the_scan(lib):
    lib.update()
    locked = lib.root / "User/Claviers"
    locked.chmod(0)
    try:
        with pytest.raises(PermissionError):
            lib.update()
    finally:
        locked.chmod(0o755)
    assert lib.rows()["Frogz"]["status"] == "indexed"
