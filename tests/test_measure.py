"""Descriptors shown to explain why two presets are close."""

import numpy as np
import pytest

from nebula import measure

RATE = 44100


def sound(freq, envelope, seconds=4.0):
    t = np.arange(int(RATE * seconds)) / RATE
    return np.column_stack([np.sin(2 * np.pi * freq * t) * envelope(t)] * 2).astype("float32")


def flat(t):
    return np.where(t < 2, 1.0, 0.0)


def test_brightness_follows_the_spectrum_not_the_level():
    low, high = sound(200, flat), sound(3000, flat)
    assert measure.brightness_hz(low, RATE) == pytest.approx(200, rel=0.15)
    assert measure.brightness_hz(high, RATE) == pytest.approx(3000, rel=0.15)
    assert measure.brightness_hz(low * 0.01, RATE) == pytest.approx(measure.brightness_hz(low, RATE), rel=0.01)
    assert 600 < measure.brightness_hz(low + high, RATE) < 1000  # halfway in octaves: 775 Hz


@pytest.mark.parametrize("rise", [0.0, 0.1, 1.0])
def test_attack_is_the_time_to_half_level(rise):
    audio = sound(440, lambda t: np.clip(t / max(rise, 1e-9), 0, 1) * flat(t))
    assert measure.attack_s(audio, RATE) == pytest.approx(rise / 2, abs=0.01)


def test_attack_ignores_a_later_swell():
    assert measure.attack_s(sound(440, lambda t: flat(t) * (0.7 + 0.15 * t)), RATE) < 0.01


def test_sustain_ends_when_the_sound_drops_for_good():
    assert measure.sustain_s(sound(440, flat), RATE) == pytest.approx(2.0, abs=0.06)
    pluck = sound(440, lambda t: 10 ** (-t / 0.2))  # 20 dB lost every 0.2 s
    assert measure.sustain_s(pluck, RATE) == pytest.approx(0.2, abs=0.06)
    echo = sound(440, lambda t: np.where((t % 1) < 0.1, 1.0, 0.0) * (t < 3))
    assert measure.sustain_s(echo, RATE) == pytest.approx(2.1, abs=0.06)


def test_descriptors_accept_silence_and_very_short_sounds():
    for audio in (np.zeros((RATE, 2), "float32"), np.ones((RATE // 10, 2), "float32")):
        for name in ("brightness_hz", "attack_s", "sustain_s"):
            assert np.isfinite(getattr(measure, name)(audio, RATE))
