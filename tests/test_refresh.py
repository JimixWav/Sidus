import json
import signal
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from sidus import analyze, config, mapdata, refresh
from sidus.adapters.vital import VitalAdapter

from test_analyze import SETTINGS as ANALYSIS, FakeModel, spread
from test_batch import SETTINGS as RENDER, FakeSynth, tone
from test_index import make_preset
from test_vital import make_preset as make_vital

LOW, HIGH = {"BA - A": 100, "BA - B": 110, "BA - C": 120}, {"PL - A": 2000, "PL - B": 2100, "PL - C": 2200}


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(analyze, "project", spread)
    monkeypatch.setattr(analyze, "SETTLE_AMONG", 3)
    root = tmp_path / "Presets" / "Pack"
    root.mkdir(parents=True)
    synth, model = FakeSynth(tmp_path / "Presets"), FakeModel()
    db = analyze.connect(tmp_path / "sidus.db")
    status_file, map_file = tmp_path / "plugin" / "refresh.json", tmp_path / "plugin" / "map.json"

    def add(sounds):
        for name, freq in sounds.items():
            (root / f"{name}.SerumPreset").write_bytes(make_preset(name))
            synth.sounds[name] = tone(freq)

    def run(synths=None, **options):
        synth.played.clear()
        model.clips = 0
        status = refresh.Status(status_file, state="running")
        options = {"workers": 2, "confirm_above_s": 3600} | options
        state = refresh.refresh(
            db, synths or [synth], model, status, renders=tmp_path / "renders", embeddings=tmp_path, map_file=map_file,
            render_settings=RENDER, analysis_settings=ANALYSIS, **options,
        )
        return state, json.loads(status_file.read_text())

    def ids(*names):
        return sorted(row[0] for row in db.execute(f"SELECT id FROM presets WHERE name IN ({','.join('?' * len(names))})", names))

    def positions():
        return {row[0]: (row[1], row[2]) for row in db.execute("SELECT preset_id, x, y FROM sounds")}

    def on_map():
        return {p["n"] for p in json.loads(map_file.read_text())["points"]}

    add(LOW | HIGH)
    return SimpleNamespace(db=db, synth=synth, model=model, root=root, add=add, run=run, ids=ids, positions=positions, on_map=on_map, map_file=map_file)


def test_a_first_refresh_builds_the_whole_map(lib):
    state, status = lib.run()
    assert state == status["state"] == "done"
    assert status["found"]["new"] == 6 and status["to_render"] == 6 and status["rendered"]["ok"] == 6
    assert status["added"] == lib.ids(*LOW, *HIGH) and status["on_map"] == 6
    assert lib.on_map() == set(LOW) | set(HIGH)


def test_new_presets_are_rendered_and_settle_while_the_others_stay(lib):
    lib.run()
    before = lib.positions()
    lib.add({"BA - D": 115, "PL - D": 2150})
    state, status = lib.run()
    assert state == "done" and sorted(lib.synth.played) == ["BA - D", "PL - D"] and lib.model.clips == 2
    assert status["added"] == lib.ids("BA - D", "PL - D") and status["found"]["new"] == 2
    after = lib.positions()
    assert {i: after[i] for i in before} == before
    low, high = after[lib.ids("BA - D")[0]][0], after[lib.ids("PL - D")[0]][0]
    assert max(before[i][0] for i in lib.ids(*LOW)) >= low and high >= min(before[i][0] for i in lib.ids(*HIGH))
    assert {"BA - D", "PL - D"} <= lib.on_map()


def test_nothing_new_renders_nothing_and_hears_nothing(lib):
    lib.run()
    before = lib.positions()
    state, status = lib.run()
    assert state == "done" and lib.synth.played == [] and lib.model.clips == 0
    assert status["to_render"] == 0 and status["added"] == []
    assert lib.positions() == before


def test_a_long_render_waits_for_a_yes(lib):
    state, status = lib.run(confirm_above_s=0)
    assert state == status["state"] == "confirm" and status["to_render"] == 6 and status["estimate_s"] > 0
    assert lib.synth.played == [] and not lib.map_file.exists()
    state, status = lib.run(confirm_above_s=0, confirmed=True)
    assert state == "done" and len(lib.synth.played) == 6


def test_a_deleted_preset_leaves_the_map(lib):
    lib.run()
    (lib.root / "PL - C.SerumPreset").unlink()
    state, status = lib.run()
    assert status["found"]["missing"] == 1 and "PL - C" not in lib.on_map() and status["on_map"] == 5


def test_a_synth_that_leaves_takes_its_presets_off_the_map(lib, tmp_path):
    presets = tmp_path / "Vital" / "Pack" / "Presets"
    presets.mkdir(parents=True)
    vital = FakeVital(tmp_path / "Vital")
    (presets / "Deep.vital").write_bytes(make_vital("Bass"))
    vital.sounds["Deep"] = tone(112)
    state, status = lib.run(synths=[lib.synth, vital])
    assert state == "done" and "Deep" in lib.on_map() and status["on_map"] == 7
    # Vital uninstalled: only Serum is found. Its preset leaves the map and every neighbour list.
    state, status = lib.run(synths=[lib.synth])
    points = json.loads(lib.map_file.read_text())["points"]
    assert state == "done" and "Deep" not in lib.on_map() and status["on_map"] == 6
    assert all(n in {p["i"] for p in points} for p in points for n in p["nn"])
    # Back again: it comes back without being heard again.
    vital.played.clear()
    state, status = lib.run(synths=[lib.synth, vital])
    assert "Deep" in lib.on_map() and vital.played == [] and status["on_map"] == 7


def test_reorganising_starts_from_the_current_positions(lib, monkeypatch):
    lib.run()
    before, seen = lib.positions(), []

    def again(vectors, settings, start=None):
        seen.append(start)
        return spread(vectors, settings) * 0.5 + 0.25

    monkeypatch.setattr(analyze, "project", again)
    state, status = lib.run(reorganise=True)
    assert state == "done" and seen[0] is not None and status["added"] == []
    assert lib.positions() != before


def test_one_refresh_at_a_time(tmp_path):
    first = refresh.lock(tmp_path / "refresh.lock")
    started = time.monotonic()
    assert first is not None and refresh.lock(tmp_path / "refresh.lock", patience_s=0.2) is None
    assert time.monotonic() - started >= 0.2  # it waited a little before giving up
    first.close()
    assert refresh.lock(tmp_path / "refresh.lock", patience_s=0) is not None


def test_stop_ends_the_renders_under_way(lib):
    """What the plug-in's Stop button does: SIGTERM to the refresh."""
    for name in lib.synth.sounds:
        lib.synth.sounds[name] = lambda attempt: time.sleep(0.5) or tone()
    previous = signal.signal(signal.SIGTERM, refresh._stop)
    threading.Timer(0.8, lambda: signal.pthread_kill(threading.main_thread().ident, signal.SIGTERM)).start()
    started = time.monotonic()
    try:
        with pytest.raises(refresh.Stopped):
            lib.run()
    finally:
        signal.signal(signal.SIGTERM, previous)
    assert time.monotonic() - started < 2 and len(lib.synth.played) == 4  # the last two never started
    # The next refresh carries on.
    lib.synth.sounds.update({name: tone(freq) for name, freq in (LOW | HIGH).items()})
    assert lib.run()[0] == "done" and len(lib.synth.played) == 4  # the two done before the stop are kept


@pytest.fixture
def home(tmp_path, monkeypatch):
    """main() as the plug-in starts it, with data/ in a temporary folder."""
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(refresh.synths, "installed", lambda: [FakeSynth(tmp_path / "Presets")])
    return tmp_path


@pytest.mark.parametrize("problem, state, code", [(refresh.Stopped, "stopped", 130), (KeyboardInterrupt, "stopped", 130), (ValueError("bad"), "failed", 1)])
def test_the_plugin_hears_how_a_refresh_ended(home, monkeypatch, problem, state, code):
    def fails(*args, **options):
        raise problem

    monkeypatch.setattr(refresh, "refresh", fails)
    monkeypatch.setattr(sys, "argv", ["sidus.refresh"])
    assert refresh.main() == code
    status = json.loads((home / "plugin" / "refresh.json").read_text())
    assert status["state"] == state and status["pid"] > 0 and "finished" in status
    if state == "failed":
        assert status["message"] == "ValueError: bad"


def test_a_second_refresh_leaves_the_first_one_alone(home, monkeypatch):
    held = refresh.lock(home / "plugin" / "refresh.lock")
    (home / "plugin" / "refresh.json").write_text('{"state": "running"}')
    monkeypatch.setattr(sys, "argv", ["sidus.refresh"])
    assert refresh.main() == 3
    assert json.loads((home / "plugin" / "refresh.json").read_text()) == {"state": "running"}
    held.close()


class FakeVital(VitalAdapter):
    """Vital, playing what `sounds` says, like the fake Serum."""

    def __init__(self, root):
        super().__init__(root)
        self.sounds, self.info, self.played = {}, {}, []

    render = FakeSynth.render


def test_vital_presets_join_the_serum_map(lib, tmp_path):
    lib.run()
    before = lib.positions()
    presets = tmp_path / "Vital" / "Pack" / "Presets"
    presets.mkdir(parents=True)
    vital = FakeVital(tmp_path / "Vital")
    for name, style, freq in (("Deep", "Bass", 112), ("Shiny", "", 2120)):
        (presets / f"{name}.vital").write_bytes(make_vital(style))
        vital.sounds[name] = tone(freq)
    state, status = lib.run(synths=[lib.synth, vital])
    assert state == "done" and sorted(vital.played) == ["Deep", "Shiny"] and lib.synth.played == []
    assert status["found"]["new"] == 2 and status["rendered"]["ok"] == 2 and status["on_map"] == 8
    after = lib.positions()
    assert {i: after[i] for i in before} == before  # the Serum map stays as it was
    points = {p["n"]: p for p in json.loads(lib.map_file.read_text())["points"]}
    names = {p["i"]: p["n"] for p in points.values()}
    assert (points["Deep"]["s"], points["BA - A"]["s"], points["Deep"]["c"]) == (3, 2, "bass")
    assert {names[i] for i in points["Deep"]["nn"]} == set(LOW)  # its neighbours are Serum basses...
    assert "Shiny" in {names[i] for i in points["PL - B"]["nn"]}  # ...and Serum presets see Vital ones
    # Nothing new: neither synth plays, and the model is not even loaded.
    vital.played.clear()
    state, status = lib.run(synths=[lib.synth, vital])
    assert state == "done" and vital.played == [] and status["to_render"] == 0 and lib.model.clips == 0


def test_the_estimate_uses_past_renders(lib):
    lib.run()
    with lib.db:
        lib.db.execute("UPDATE renders SET seconds = 2")
    assert refresh.estimate_s(lib.db, {"serum2": 0}, 4) == 0
    assert refresh.estimate_s(lib.db, {"serum2": 100}, 4) == pytest.approx(100 * 2 / 4 + refresh.MODEL_LOAD_S + 100 * refresh.EMBED_S)
    # A synth never rendered before counts 1.5 s a preset; the model loads once.
    assert refresh.estimate_s(lib.db, {"serum2": 100, "vital": 40}, 4) == pytest.approx((100 * 2 + 40 * 1.5) / 4 + refresh.MODEL_LOAD_S + 140 * refresh.EMBED_S)
