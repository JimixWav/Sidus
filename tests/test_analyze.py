import sqlite3
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile

from sidus import analyze, index
from sidus.adapters.serum2 import Serum2Adapter

from test_index import make_preset

RATE = 22050
SETTINGS = analyze.Settings(Path("unused"), "rev1", neighbours=3, voters=3, min_share=0.6, guessed_types=("bass", "pluck"), umap={"n_neighbors": 5, "min_dist": 0.1, "metric": "cosine", "random_state": 0})
# name -> frequency: three low, three high, and two whose name says nothing
SOUNDS = {"BA - A": 100, "BA - B": 110, "BA - C": 120, "PL - A": 2000, "PL - B": 2100, "PL - C": 2200, "Mystery": 2050, "Enigma": 105}


class FakeModel:
    """Hears the energy in a few frequency bands."""

    def __init__(self):
        self.clips = 0

    def __call__(self):
        return self

    def audio(self, clips):
        self.clips += len(clips)
        spectra = np.array([np.abs(np.fft.rfft(c, 48000))[:3000] for c in clips])
        vectors = np.array([np.convolve(s, np.ones(300))[::50] for s in spectra]) + 1e-3
        return (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).astype("f4")

    def text(self, sentences):
        tones = {"low": 105, "high": 2050}
        heard = [next(freq for word, freq in tones.items() if word in sentence) for sentence in sentences]
        return self.audio([np.sin(2 * np.pi * freq * np.arange(48000) / 48000) for freq in heard])


def write_tone(path, freq):
    t = np.arange(RATE) / RATE
    soundfile.write(path, np.column_stack([np.sin(2 * np.pi * freq * t)] * 2) * 0.1, RATE)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    # UMAP takes ten seconds to compile: one test uses the real one.
    real_project = analyze.project
    monkeypatch.setattr(analyze, "project", lambda vectors, settings, start=None: vectors[:, :2])
    root, renders, file = tmp_path / "Presets", tmp_path / "renders", tmp_path / "embeddings" / "serum2.npy"
    (root / "Pack").mkdir(parents=True)
    renders.mkdir()
    for name in SOUNDS:
        (root / "Pack" / f"{name}.SerumPreset").write_bytes(make_preset(name))
    db = analyze.connect(tmp_path / "sidus.db")
    synth = Serum2Adapter(root)
    index.update(db, synth)
    ids = {r["name"]: r["id"] for r in db.execute("SELECT id, name FROM presets")}

    def render(name, freq=None, status="ok", at="t1"):
        write_tone(renders / f"{ids[name]}.flac", freq or SOUNDS[name])
        with db:
            db.execute("INSERT OR REPLACE INTO renders (preset_id, sha1, settings, status, reason, seconds, rendered_at) VALUES (?, '', '', ?, '', 1, ?)", (ids[name], status, at))

    for name in SOUNDS:
        render(name)
    model = FakeModel()

    def run(settings=SETTINGS, **options):
        model.clips = 0
        return analyze.run(db, [analyze.Library("serum2", renders, file)], model, settings, **options)

    return SimpleNamespace(
        db=db, ids=ids, synth=synth, renders=renders, file=file, model=model, render=render, run=run, project=real_project,
        stored=lambda: analyze.Embeddings.load(file),
        near=lambda name: [r[0] for r in db.execute("SELECT p.name FROM neighbours n JOIN presets p ON p.id = n.neighbour_id WHERE n.preset_id = ? ORDER BY rank", (ids[name],))],
        kind=lambda name: tuple(db.execute("SELECT category, category_source FROM preset_types WHERE preset_id = ?", (ids[name],)).fetchone()),
    )


def test_every_usable_render_is_analysed(lib):
    summary = lib.run()
    assert (summary.embedded, summary.up_to_date, summary.unreadable) == (8, 0, 0)
    assert sorted(lib.stored().ids) == sorted(lib.ids.values())
    rows = {r["preset_id"]: r for r in lib.db.execute("SELECT * FROM sounds")}
    assert rows[lib.ids["BA - A"]]["brightness_hz"] < 300 < 1500 < rows[lib.ids["PL - A"]]["brightness_hz"]
    assert all(r["x"] is not None for r in rows.values())


def test_neighbours_are_the_closest_sounds(lib):
    lib.run()
    assert set(lib.near("BA - B")) == {"BA - A", "BA - C", "Enigma"}
    assert set(lib.near("PL - B")) <= {"PL - A", "PL - C", "Mystery"}


def test_a_second_run_does_not_even_load_the_model(lib):
    lib.run()
    before = lib.file.read_bytes()

    def no_model():
        raise AssertionError("the model was loaded")

    summary = analyze.run(lib.db, [analyze.Library("serum2", lib.renders, lib.file)], no_model, SETTINGS)
    assert (summary.embedded, summary.up_to_date) == (0, 8)
    assert lib.file.read_bytes() == before


def test_only_new_renders_go_through_the_model(lib):
    lib.run()
    lib.render("BA - A", freq=2150, at="t2")
    assert lib.run().embedded == lib.model.clips == 1
    assert set(lib.near("BA - A")) <= {"PL - A", "PL - B", "PL - C", "Mystery"}
    assert len(lib.stored().ids) == 8


def test_another_model_revision_starts_over(lib):
    lib.run()
    assert lib.run(replace(SETTINGS, revision="rev2")).embedded == 8


def test_an_interrupted_run_carries_on(lib, monkeypatch):
    monkeypatch.setattr(analyze, "CHUNK", 3)
    hear = lib.model.audio

    def stops(clips):
        if lib.model.clips >= 6:
            raise KeyboardInterrupt
        return hear(clips)

    monkeypatch.setattr(lib.model, "audio", stops)
    with pytest.raises(KeyboardInterrupt):
        lib.run()
    monkeypatch.setattr(lib.model, "audio", hear)
    summary = lib.run()
    assert (summary.embedded, summary.up_to_date) == (2, 6)


def test_a_lost_file_or_a_lost_row_is_made_again(lib):
    lib.run()
    lib.file.unlink()
    assert lib.run().embedded == 8
    with lib.db:
        lib.db.execute("DELETE FROM sounds WHERE preset_id = ?", (lib.ids["BA - A"],))
    assert lib.run().embedded == 1


def test_presets_that_lose_their_sound_leave_the_map(lib):
    lib.run()
    with lib.db:
        lib.db.execute("UPDATE renders SET status = 'failed' WHERE preset_id = ?", (lib.ids["BA - A"],))
        lib.db.execute("UPDATE presets SET status = 'missing' WHERE id = ?", (lib.ids["PL - A"],))
    (lib.renders / f"{lib.ids['Mystery']}.flac").unlink()
    lib.render("Enigma", at="t2")
    (lib.renders / f"{lib.ids['Enigma']}.flac").write_bytes(b"not audio")
    summary = lib.run()
    assert (summary.removed, summary.unreadable) == (2, 1)
    left = set(lib.ids.values()) - {lib.ids[n] for n in ("BA - A", "PL - A", "Enigma")}
    assert set(lib.stored().ids) == left  # Mystery was analysed before its file went away
    for table, column in (("sounds", "preset_id"), ("neighbours", "preset_id"), ("neighbours", "neighbour_id")):
        assert {r[0] for r in lib.db.execute(f"SELECT {column} FROM {table}")} <= left


def test_untrained_weights_are_noticed(lib, monkeypatch):
    monkeypatch.setattr(lib.model, "audio", lambda clips: np.full((len(clips), 4), 0.5, "f4"))
    for number in range(20):
        lib.db.execute("INSERT INTO presets SELECT NULL, plugin, path || ?, sha1, mtime, name, author, pack, folder, tags, description, category_raw, category, category_source, status, status_reason FROM presets WHERE id = 1", (number,))
        new = lib.db.execute("SELECT max(id) FROM presets").fetchone()[0]
        lib.db.execute("INSERT INTO renders (preset_id, sha1, settings, status, reason, seconds, rendered_at) VALUES (?, '', '', 'ok', '', 1, 't1')", (new,))
        write_tone(lib.renders / f"{new}.flac", 100)
    with pytest.raises(RuntimeError, match="untrained"):
        lib.run()


def test_untyped_presets_take_the_type_of_their_neighbours(lib):
    assert lib.run().guessed == 2
    assert lib.kind("Mystery") == ("pluck", "guessed")
    assert lib.kind("Enigma") == ("bass", "guessed")
    assert lib.kind("BA - A") == ("bass", "name")


def test_guesses_survive_a_full_index(lib):
    lib.run()
    index.update(lib.db, lib.synth, full=True)
    assert lib.kind("Mystery") == ("pluck", "guessed")


def test_types_that_are_not_guessed_reliably_stay_unknown(lib):
    lib.run()
    assert lib.run(replace(SETTINGS, guessed_types=("bass",))).guessed == 1
    assert lib.kind("Mystery") == (None, "none")


def test_doubtful_renders_and_vague_types_do_not_make_guesses(lib):
    for name in ("PL - A", "PL - B", "PL - C"):
        lib.render(name, status="flagged", at="t2")
    with lib.db:
        lib.db.execute("UPDATE presets SET category = 'other' WHERE name LIKE 'BA%'")
    assert lib.run().guessed == 0
    assert len(lib.near("PL - A")) == 3  # still on the map


def test_vote_weighs_and_reports_the_agreement():
    table = np.array([[0.9, 0.5, 0.45, 0.1], [0.1, 0.5, 0.5, 0.5]])
    kinds, shares = analyze.vote(table, np.array(["bass", "pad", "pad", "fx"]), 3)
    assert list(kinds) == ["pad", "pad"] and shares[0] == pytest.approx(0.95 / 1.85) and shares[1] == pytest.approx(2 / 3)


def test_search_by_text(lib):
    lib.run()
    found = analyze.search(lib.stored(), lib.model, "high", count=4)
    names = {i: n for n, i in lib.ids.items()}
    assert {names[i] for i, _ in found} == {"PL - A", "PL - B", "PL - C", "Mystery"}
    assert found[0][1] >= found[-1][1]


def test_the_real_projection_is_repeatable_and_separates_groups(lib):
    rng = np.random.default_rng(0)
    vectors = np.vstack([rng.normal(c, 0.1, (15, 8)) for c in (np.eye(8)[0] * 3, np.eye(8)[1] * 3)]).astype("f4")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    points = lib.project(vectors, SETTINGS.umap)
    assert np.array_equal(points, lib.project(vectors, SETTINGS.umap))
    assert points.min() >= 0 and points.max() <= 1
    centres = points[:15].mean(axis=0), points[15:].mean(axis=0)
    assert np.linalg.norm(centres[0] - centres[1]) > 2 * max(points[:15].std(), points[15:].std())
    # Starting from a map: repeatable too, and the groups stay where they were.
    shifted = np.where(np.arange(30)[:, None] < 15, [0.2, 0.5], [0.8, 0.5]) + rng.normal(0, 0.01, (30, 2))
    again = lib.project(vectors, SETTINGS.umap, start=shifted)
    assert np.array_equal(again, lib.project(vectors, SETTINGS.umap, start=shifted))
    assert again.min() >= 0 and again.max() <= 1
    assert abs(again[:15].mean(axis=0) - [0.2, 0.5]).max() < 0.1 and abs(again[15:].mean(axis=0) - [0.8, 0.5]).max() < 0.1


def test_a_table_cannot_be_read_with_truncated_sources(lib):
    lib.run()
    assert all(len(s) == 40 for s in lib.stored().sources)


def test_schema_can_be_created_twice(tmp_path):
    analyze.connect(tmp_path / "a.db").close()
    db = analyze.connect(tmp_path / "a.db")
    assert isinstance(db, sqlite3.Connection) and db.execute("SELECT count(*) FROM preset_types").fetchone()[0] == 0


def spread(vectors, settings, start=None):
    """A fake map: low sounds on the left, high ones on the right."""
    return np.column_stack([vectors.argmax(axis=1) / vectors.shape[1], np.full(len(vectors), 0.5)])


def positions(lib):
    return {row[0]: (row[1], row[2]) for row in lib.db.execute("SELECT preset_id, x, y FROM sounds")}


def add(lib, tmp_path, name, freq):
    (tmp_path / "Presets" / "Pack" / f"{name}.SerumPreset").write_bytes(make_preset(name))
    index.update(lib.db, lib.synth)
    lib.ids[name] = lib.db.execute("SELECT id FROM presets WHERE name = ?", (name,)).fetchone()[0]
    lib.render(name, freq)


@pytest.fixture
def frozen(lib, monkeypatch):
    monkeypatch.setattr(analyze, "project", spread)
    monkeypatch.setattr(analyze, "SETTLE_AMONG", 3)  # 8 sounds in two groups: the 3 closest are in one
    lib.run()

    def no_projection(vectors, settings, start=None):
        raise AssertionError("the map was computed again")

    monkeypatch.setattr(analyze, "project", no_projection)
    return positions(lib)


def test_the_map_is_frozen_and_a_new_sound_settles_among_its_neighbours(lib, frozen, tmp_path):
    add(lib, tmp_path, "BA - D", 115)
    summary = lib.run()
    after = positions(lib)
    assert summary.placed == [lib.ids["BA - D"]]
    assert {i: after[i] for i in frozen} == frozen
    lows = [frozen[lib.ids[n]][0] for n in ("BA - A", "BA - B", "BA - C")]
    assert abs(after[lib.ids["BA - D"]][0] - np.mean(lows)) < 0.05


def test_a_sound_that_changed_moves_and_no_other_does(lib, frozen):
    lib.render("BA - A", freq=2150, at="t2")
    summary = lib.run()
    after = positions(lib)
    assert summary.placed == [lib.ids["BA - A"]]
    assert after[lib.ids["BA - A"]][0] > 0.5  # among the high sounds now
    assert all(after[i] == p for i, p in frozen.items() if i != lib.ids["BA - A"])


def test_nothing_new_nothing_moves(lib, frozen):
    assert lib.run().placed == [] and positions(lib) == frozen


def test_reorganising_starts_from_the_current_map(lib, frozen, monkeypatch):
    seen = []

    def again(vectors, settings, start=None):
        seen.append(start)
        return spread(vectors, settings) * 0.5 + 0.25

    monkeypatch.setattr(analyze, "project", again)
    lib.run(how="reorganise")
    ids = lib.stored().ids.tolist()
    assert np.array_equal(seen[0], np.array([frozen[i] for i in ids]))
    assert positions(lib) != frozen
    lib.run(how="full")
    assert seen[1] is None
    with pytest.raises(ValueError, match="layout"):
        lib.run(how="shuffle")


def test_a_new_sound_is_not_pulled_away_by_a_lone_neighbour():
    placed = np.array([[0.2, 0.2], [0.21, 0.2], [0.2, 0.22], [0.9, 0.9]])
    similarity = np.array([[0.9, 0.8, 0.7, 0.95]])  # the closest sound sits alone, far away
    x, y = analyze.settle(similarity, placed)[0]
    assert abs(x - 0.2) < 0.02 and abs(y - 0.2) < 0.02


def test_new_points_never_hide_each_other_or_the_old_ones():
    rng = np.random.default_rng(0)
    placed = rng.uniform(0.3, 0.7, (400, 2))
    targets = np.repeat(placed[:1], 5, axis=0)  # five new sounds that all aim at the same old point
    spots = analyze.separate(targets, placed)
    usual = np.median(np.sort(np.linalg.norm(placed[:, None] - placed[None], axis=2), axis=1)[:, 1])
    everything = np.vstack([placed, spots])
    gaps = np.linalg.norm(everything[:, None] - everything[None], axis=2)
    np.fill_diagonal(gaps, np.inf)
    assert gaps[400:].min() >= usual - 1e-9
    assert np.linalg.norm(spots - placed[0], axis=1).max() < 6 * usual  # still next to their target
    assert np.array_equal(spots, analyze.separate(targets, placed))  # and always the same spots


def test_alignment_turns_scales_and_shifts_but_never_mirrors():
    rng = np.random.default_rng(0)
    target = rng.uniform(0, 1, (50, 2))
    turn = np.array([[np.cos(1.0), -np.sin(1.0)], [np.sin(1.0), np.cos(1.0)]])
    assert np.allclose(analyze.align(target @ turn * 3 + 7, target), target)
    mirrored = analyze.align(target * [-1, 1], target)
    assert not np.allclose(mirrored, target)
