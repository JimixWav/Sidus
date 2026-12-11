import json
import os
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile

from nebula import batch, index, measure
from nebula.adapters.base import RenderProtocol, RenderResult
from nebula.adapters.serum2 import Serum2Adapter

from test_index import make_preset

RATE = 22050
SETTINGS = batch.Settings(RenderProtocol(sample_rate=RATE, hold_s=1.0, release_s=1.0))


def tone(freq=440.0, gain=0.1, seconds=2.0):
    t = np.arange(int(RATE * seconds)) / RATE
    return np.column_stack([np.sin(2 * np.pi * freq * t)] * 2).astype("float32") * np.float32(gain)


class FakeSynth(Serum2Adapter):
    """Plays what `sounds` says: audio, or a function called with the number of earlier attempts."""

    def __init__(self, root):
        super().__init__(root)
        self.sounds, self.info, self.played = {}, {}, []

    def render(self, path, out_path, protocol):
        if path is None:
            soundfile.write(out_path, tone(3000), RATE, subtype="FLOAT")
            return RenderResult(True)
        name = path.stem
        sound = self.sounds.get(name, tone())
        self.played.append(name)
        if callable(sound):
            sound = sound(self.played.count(name) - 1)
        if isinstance(sound, str):
            return RenderResult(False, 0.1, sound)
        soundfile.write(out_path, sound, RATE, subtype="FLOAT")
        return RenderResult(True, 0.1, info={"read_back": self.info.get(name)})


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "Presets"
    (root / "Pack").mkdir(parents=True)
    for name in "ABCD":
        (root / "Pack" / f"{name}.SerumPreset").write_bytes(make_preset(name))
    db = batch.connect(tmp_path / "nebula.db")
    synth = FakeSynth(root)
    index.update(db, synth)
    out = tmp_path / "renders"

    def run(settings=SETTINGS, **options):
        synth.played.clear()
        return batch.run(db, synth, settings, out, 2, **options)

    def rows():
        return {r["name"]: dict(r) for r in db.execute("SELECT p.name, r.* FROM renders r JOIN presets p ON p.id = r.preset_id")}

    return SimpleNamespace(root=root, db=db, synth=synth, out=out, run=run, rows=rows)


def test_every_preset_gets_a_levelled_file_and_a_row(lib):
    lib.synth.sounds = {"A": tone(gain=0.005), "B": tone(gain=2.0)}  # B peaks at +6 dBFS: loud, not broken
    summary = lib.run()
    assert (summary.ok, summary.flagged, summary.failed) == (4, 0, 0)
    for row in lib.rows().values():
        audio, rate = soundfile.read(lib.out / f"{row['preset_id']}.flac", always_2d=True)
        assert rate == RATE and audio.shape == (RATE * 2, 2)
        assert measure.loudness_lufs(audio, rate) == pytest.approx(-18, abs=0.1)
    assert lib.rows()["B"]["peak_dbfs"] == pytest.approx(6.02, abs=0.01)
    assert sorted(p.suffix for p in lib.out.iterdir()) == [".flac"] * 4


def test_a_spiky_sound_stays_under_the_ceiling(lib):
    click = np.zeros((RATE * 2, 2), dtype="float32")
    click[100:110] = 0.5
    lib.synth.sounds = {"A": click}
    lib.run()
    row = lib.rows()["A"]
    audio, _ = soundfile.read(lib.out / f"{row['preset_id']}.flac")
    assert measure.peak_dbfs(audio) == pytest.approx(-1, abs=0.01)
    assert row["lufs"] + row["gain_db"] < -18


def test_a_second_run_renders_nothing(lib):
    lib.run()
    assert (lib.run().up_to_date, lib.synth.played) == (4, [])


def test_an_interrupted_run_resumes_where_it_stopped(lib):
    def interrupt(attempt):
        if not attempt:
            raise KeyboardInterrupt
        return tone()

    order = [row["path"][-13] for row in batch.pending(lib.db, "serum2", SETTINGS, lib.out)]
    lib.synth.sounds = {order[-1]: interrupt}
    with pytest.raises(KeyboardInterrupt):
        lib.run()
    saved = set(lib.rows())
    assert saved and order[-1] not in saved
    lib.synth.sounds = {}
    assert lib.run().ok == 4 - len(saved)
    assert set(lib.synth.played) == set("ABCD") - saved and len(lib.rows()) == 4


def test_only_what_changed_is_rendered_again(lib):
    lib.run()
    ids = {name: row["preset_id"] for name, row in lib.rows().items()}
    (lib.out / f"{ids['A']}.flac").unlink()
    path = lib.root / "Pack/B.SerumPreset"
    path.write_bytes(make_preset("B", presetAuthor="someone else"))
    os.utime(path, ns=(1, 1))
    index.update(lib.db, lib.synth)
    lib.run()
    assert sorted(lib.synth.played) == ["A", "B"]
    lib.run(batch.Settings(SETTINGS.protocol, target_lufs=-20.0))
    assert sorted(lib.synth.played) == list("ABCD")


def test_indexing_again_keeps_the_render_results(lib):
    lib.synth.sounds = {"A": "worker died"}
    lib.run()
    before = lib.rows()
    index.update(lib.db, lib.synth, full=True)
    assert lib.rows() == before
    lib.run()
    assert lib.synth.played == []


def test_a_failure_is_tried_again_alone_then_recorded(lib):
    lib.synth.sounds = {"A": "timeout after 60 s", "B": lambda attempt: tone() if attempt else "worker died"}
    summary = lib.run()
    assert (summary.ok, summary.failed) == (3, 1)
    assert sorted(lib.synth.played) == ["A", "A", "B", "B", "C", "D"]
    row = lib.rows()["A"]
    assert (row["status"], row["reason"]) == ("failed", "timeout after 60 s")
    assert not (lib.out / f"{row['preset_id']}.flac").exists()
    assert lib.run().up_to_date == 4  # a known failure is not tried forever
    lib.synth.sounds = {}
    assert lib.run(retry_failed=True).ok == 1 and lib.rows()["A"]["status"] == "ok"


def test_a_failure_does_not_leave_the_previous_audio_behind(lib):
    lib.run()
    lib.synth.sounds = {"A": "worker died"}
    lib.run(batch.Settings(SETTINGS.protocol, target_lufs=-20.0))
    assert not (lib.out / f"{lib.rows()['A']['preset_id']}.flac").exists()


@pytest.mark.parametrize(
    "sound, reason",
    [(tone(gain=0.0), "silent"), (tone(gain=0.0005), "silent"), (tone() * np.float32("nan"), "invalid audio: NaN or infinite samples")],
    ids=["digital-silence", "below-60-dbfs", "nan"],
)
def test_unusable_audio_is_a_failure(lib, sound, reason):
    lib.synth.sounds = {"A": sound}
    lib.run()
    assert (lib.rows()["A"]["status"], lib.rows()["A"]["reason"]) == ("failed", reason)


def test_a_short_hit_is_not_silence():
    hit = np.zeros((RATE * 6, 2), dtype="float32")
    hit[:200] = tone(gain=0.03)[:200]
    assert measure.rms_dbfs(hit) < measure.SILENCE_DBFS and batch.problems(hit, RATE) == ""


def test_doubtful_renders_are_kept_and_explained(lib):
    lib.synth.sounds = {"A": tone(3000, gain=0.5), "B": tone(gain=20.0)}
    lib.synth.info = {"C": {"lost_files": ["Noises/x.wav"]}, "D": {"mismatches": {"osc": [1, 2]}}}
    assert lib.run().flagged == 4
    rows = lib.rows()
    assert "like the init preset" in rows["A"]["reason"]
    assert "runaway level (+26 dBFS peak)" in rows["B"]["reason"]
    assert rows["C"]["reason"] == "missing file: Noises/x.wav"
    assert rows["D"]["reason"] == "parameters differ after loading: osc"
    assert json.loads(rows["C"]["read_back"]) == {"lost_files": ["Noises/x.wav"]}
    assert len(list(lib.out.glob("*.flac"))) == 4


def test_nothing_runs_when_the_synth_does_not_work(lib, monkeypatch):
    monkeypatch.setattr(lib.synth, "render", lambda *_: RenderResult(False, reason="no licence"))
    with pytest.raises(RuntimeError, match="no licence"):
        lib.run()
    assert lib.rows() == {}


def test_verify_replaces_a_render_that_was_wrong_under_load(lib):
    lib.synth.sounds = {"A": lambda attempt: tone(880 if attempt else 440)}
    lib.run()
    before = lib.rows()["A"]
    lib.synth.sounds = {"A": tone(880)}
    checked, differences = batch.verify(lib.db, lib.synth, SETTINGS, lib.out)
    assert checked == 4 and [d["name"] for d in differences] == ["A"]
    assert differences[0]["spectral_distance"] > 1
    assert lib.rows()["A"]["lufs"] != before["lufs"]
    assert batch.verify(lib.db, lib.synth, SETTINGS, lib.out)[1] == []
    assert len(list(lib.out.iterdir())) == 4


def test_limit(lib):
    assert lib.run(limit=1).ok == 1 and lib.run().ok == 3
