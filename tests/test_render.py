import subprocess
import sys
import time

import numpy as np
import pytest

from nebula import measure, render
from nebula.adapters.base import RenderProtocol


def test_sandbox_blocks_writes_only_in_protected_folders(tmp_path):
    locked, free = tmp_path / "locked folder", tmp_path / "free"
    locked.mkdir(), free.mkdir()
    (locked / "preset").write_text("original")
    profile = render.sandbox_profile([str(locked)])

    def sh(script):
        return subprocess.run([render.SANDBOX, "-p", profile, "/bin/sh", "-c", script], cwd=tmp_path, capture_output=True).returncode

    assert sh("echo x > 'locked folder/new'") != 0
    assert sh("echo x > 'locked folder/preset'") != 0
    assert sh("mv 'locked folder/preset' free/") != 0
    assert sh("rm 'locked folder/preset'") != 0
    assert sh("cat 'locked folder/preset' && echo x > free/new") == 0
    assert (locked / "preset").read_text() == "original"


def test_hung_process_is_killed():
    started = time.perf_counter()
    code, _ = render.run_isolated([sys.executable, "-c", "import time; time.sleep(60)"], timeout_s=1)
    assert code is None and time.perf_counter() - started < 10


def test_unreadable_preset_is_a_failed_result_not_an_exception(tmp_path):
    bad = tmp_path / "bad.SerumPreset"
    bad.write_bytes(b"not a preset")
    result = render.render_isolated("unknown-synth", bad, tmp_path / "out.wav", RenderProtocol())
    assert not result.ok and "unknown plugin" in result.reason


@pytest.mark.parametrize("gain", [1.0, 0.1])
def test_spectral_distance_ignores_level_but_not_timbre(gain):
    rate = 44100
    t = np.arange(rate) / rate
    low, high = (np.column_stack([np.sin(2 * np.pi * f * t)] * 2) for f in (110, 1760))
    assert measure.spectral_distance(low, low * gain, rate) < 0.5
    assert measure.spectral_distance(low, high, rate) > 5


def test_levels():
    square = np.ones((1000, 2)) * 0.5
    assert measure.rms_dbfs(square) == pytest.approx(-6.02, abs=0.01)
    assert measure.rms_dbfs(np.zeros((10, 2))) < measure.SILENCE_DBFS


def test_shared_silence_does_not_make_sounds_look_alike():
    rate = 44100
    t = np.arange(rate) / rate
    low, high = (np.column_stack([np.sin(2 * np.pi * f * t)] * 2) for f in (110, 1760))
    padding = np.zeros((rate * 3, 2))
    short = measure.spectral_distance(low, high, rate)
    padded = measure.spectral_distance(np.vstack([low, padding]), np.vstack([high, padding]), rate)
    assert padded == pytest.approx(short, rel=0.15)


def test_nothing_is_left_behind(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    render.render_isolated("unknown-synth", None, tmp_path / "out" / "a.wav", RenderProtocol())
    assert [p.name for p in tmp_path.iterdir()] == ["out"]


@pytest.mark.parametrize("rate", [44100, 48000])
def test_loudness_matches_the_standard(rate):
    """ITU-R BS.1770: a 997 Hz full-scale sine reads -3.01 LUFS on one channel, 0 on two."""
    t = np.arange(rate * 3) / rate
    sine = np.sin(2 * np.pi * 997 * t)
    stereo = np.column_stack([sine, sine])
    assert measure.loudness_lufs(stereo, rate) == pytest.approx(0, abs=0.05)
    assert measure.loudness_lufs(np.column_stack([sine, 0 * sine]), rate) == pytest.approx(-3.01, abs=0.05)
    assert measure.loudness_lufs(stereo * 0.1, rate) == pytest.approx(-20, abs=0.05)
    padded = np.vstack([stereo, np.zeros((rate * 5, 2))])
    assert measure.loudness_lufs(padded, rate) == pytest.approx(0, abs=0.4)
    assert measure.loudness_lufs(np.zeros((rate, 2)), rate) < -100
