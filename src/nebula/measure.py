"""Simple audio measurements used to check renders."""

from __future__ import annotations

import numpy as np
from scipy.signal import lfilter, stft

SILENCE_DBFS = -60.0
_FLOOR_DB = -80.0
_ACTIVE_DB = -60.0


def dbfs(value: float) -> float:
    return float(20 * np.log10(max(value, 1e-12)))


def rms_dbfs(audio: np.ndarray) -> float:
    return dbfs(float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))))


def peak_dbfs(audio: np.ndarray) -> float:
    return dbfs(float(np.abs(audio).max()))


def loudest_dbfs(audio: np.ndarray, sample_rate: int, window_s: float = 0.1) -> float:
    """RMS of the loudest window: unlike the overall RMS, a short hit is not diluted."""
    power = np.square(audio, dtype=np.float64).mean(axis=1)
    size = max(1, int(window_s * sample_rate))
    blocks = [power[i : i + size].mean() for i in range(0, len(power), size)]
    return dbfs(float(np.sqrt(max(blocks))))


def _k_weighted(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """The two filters of ITU-R BS.1770 (head response, then low cut), for any rate."""
    k, q, high = np.tan(np.pi * 1681.974450955533 / sample_rate), 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    band, a0 = high**0.4996667741545416, 1 + k / q + k * k
    shelf = [(high + band * k / q + k * k) / a0, 2 * (k * k - high) / a0, (high - band * k / q + k * k) / a0]
    audio = lfilter(shelf, [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0], audio, axis=0)
    k, q = np.tan(np.pi * 38.13547087602444 / sample_rate), 0.5003270373238773
    a0 = 1 + k / q + k * k
    return lfilter([1, -2, 1], [1, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0], audio, axis=0)


def loudness_lufs(audio: np.ndarray, sample_rate: int) -> float:
    """Integrated loudness (ITU-R BS.1770): silence around a short sound is ignored.

    A sound too quiet for the standard's -70 LUFS gate gets its loudest 400 ms."""
    size, hop = int(0.4 * sample_rate), int(0.1 * sample_rate)
    energy = np.cumsum(np.square(_k_weighted(audio.astype(np.float64), sample_rate)).sum(axis=1))
    energy = np.concatenate([[0.0], energy])
    starts = np.arange(0, max(1, len(audio) - size + 1), hop)
    blocks = np.maximum((energy[np.minimum(starts + size, len(audio))] - energy[starts]) / size, 1e-12)
    levels = -0.691 + 10 * np.log10(blocks)
    heard = levels > -70
    if not heard.any():
        return float(levels.max())
    gate = -0.691 + 10 * np.log10(blocks[heard].mean()) - 10
    return float(-0.691 + 10 * np.log10(blocks[heard & (levels > gate)].mean()))


def _mel_filters(sample_rate: int, n_fft: int, bands: int) -> np.ndarray:
    def to_mel(hz):
        return 2595 * np.log10(1 + np.asarray(hz) / 700)

    freqs = to_mel(np.fft.rfftfreq(n_fft, 1 / sample_rate))
    edges = np.linspace(to_mel(30), to_mel(min(16000, sample_rate / 2)), bands + 2)
    rising = (freqs - edges[:-2, None]) / np.diff(edges)[:-1, None]
    falling = (edges[2:, None] - freqs) / np.diff(edges)[1:, None]
    return np.clip(np.minimum(rising, falling), 0, None)


def log_mel(audio: np.ndarray, sample_rate: int, bands: int = 48, n_fft: int = 4096) -> np.ndarray:
    """Level-independent log-mel spectrogram in dB below its own maximum."""
    mono = audio.mean(axis=1)
    _, _, spectrum = stft(mono, sample_rate, nperseg=n_fft, noverlap=n_fft // 2)
    power = _mel_filters(sample_rate, n_fft, bands) @ np.abs(spectrum) ** 2
    db = 10 * np.log10(np.maximum(power, 1e-20))
    return np.maximum(db - db.max(), _FLOOR_DB)


def spectral_distance(a: np.ndarray, b: np.ndarray, sample_rate: int) -> float:
    """Mean absolute difference in dB between two level-matched spectrograms.

    Frames where both sounds are silent are ignored: counting them would make any
    two short sounds look alike.
    """
    x, y = log_mel(a, sample_rate), log_mel(b, sample_rate)
    active = (x.max(axis=0) > _ACTIVE_DB) | (y.max(axis=0) > _ACTIVE_DB)
    return float(np.mean(np.abs(x - y)[:, active]))
