"""Simple audio measurements used to check renders."""

from __future__ import annotations

import numpy as np
from scipy.signal import stft

SILENCE_DBFS = -60.0
_FLOOR_DB = -80.0
_ACTIVE_DB = -60.0


def dbfs(value: float) -> float:
    return float(20 * np.log10(max(value, 1e-12)))


def rms_dbfs(audio: np.ndarray) -> float:
    return dbfs(float(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))))


def peak_dbfs(audio: np.ndarray) -> float:
    return dbfs(float(np.abs(audio).max()))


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
