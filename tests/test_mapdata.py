import json

from sidus import mapdata

from test_analyze import lib  # noqa: F401  fixture: eight analysed presets


def test_every_placed_preset_is_exported_with_neighbours_on_the_map(lib):
    lib.run()
    data = mapdata.build(lib.db)
    points = {p["i"]: p for p in data["points"]}
    assert set(points) == set(lib.ids.values())
    assert data["format"] == mapdata.FORMAT
    for p in points.values():
        assert 0 <= p["x"] <= 1 and 0 <= p["y"] <= 1
        assert p["nn"] and set(p["nn"]) <= set(points) and p["i"] not in p["nn"]
        assert p["s"] == 2 and p["w"] == ""
    # The neighbours keep their order, closest first, as in the database.
    first = lib.ids["BA - A"]
    stored = [n for (n,) in lib.db.execute("SELECT neighbour_id FROM neighbours WHERE preset_id = ? ORDER BY rank", (first,))]
    assert points[first]["nn"] == stored


def test_types_come_from_the_view_with_guesses_marked(lib):
    lib.run()
    points = {p["n"]: p for p in mapdata.build(lib.db)["points"]}
    assert points["BA - A"]["c"] == "bass" and points["BA - A"]["g"] == 0
    assert (points["Enigma"]["c"], points["Enigma"]["g"]) == ("bass", 1)


def test_doubtful_renders_carry_their_reason_in_french_and_missing_presets_leave(lib):
    lib.run()
    with lib.db:
        lib.db.execute("UPDATE renders SET status = 'flagged', reason = 'missing file: /x.wav' WHERE preset_id = ?", (lib.ids["PL - A"],))
        lib.db.execute("UPDATE presets SET status = 'missing' WHERE id = ?", (lib.ids["PL - B"],))
    points = {p["n"]: p for p in mapdata.build(lib.db)["points"]}
    assert points["PL - A"]["w"] == "fichier introuvable: /x.wav"
    assert "PL - B" not in points
    assert all(lib.ids["PL - B"] not in p["nn"] for p in points.values())


def test_the_file_is_replaced_in_one_piece(lib, tmp_path):
    lib.run()
    path = tmp_path / "plugin" / "map.json"
    mapdata.write(mapdata.build(lib.db), path)
    assert len(json.loads(path.read_text(encoding="utf-8"))["points"]) == len(lib.ids)
    assert not path.with_suffix(".partial").exists()
