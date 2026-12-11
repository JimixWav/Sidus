"""CLAP: turns sounds and sentences into vectors that can be compared with each other.

The model is read from data/models/ and never downloaded. torch and transformers take
seconds to import, so they are only loaded with the first `Clap`.
"""

from __future__ import annotations

import os
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

SAMPLE_RATE = 48000


def to_clap_rate(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Mono, at the rate the model expects."""
    common = gcd(sample_rate, SAMPLE_RATE)
    return resample_poly(audio.mean(axis=1), SAMPLE_RATE // common, sample_rate // common).astype("float32")


class Clap:
    def __init__(self, folder: Path, batch_size: int = 16):
        if not (folder / "config.json").is_file():
            raise FileNotFoundError(f"no CLAP model in {folder}")
        os.environ["HF_HUB_OFFLINE"] = "1"
        import torch
        from transformers import ClapModel, ClapProcessor

        self._torch, self._batch_size = torch, batch_size
        self._device = "mps" if torch.backends.mps.is_available() else "cpu"
        self._model = ClapModel.from_pretrained(folder, local_files_only=True).to(self._device).eval()
        self._processor = ClapProcessor.from_pretrained(folder, local_files_only=True)

    def _vectors(self, features, inputs) -> np.ndarray:
        with self._torch.inference_mode():
            vectors = features(**inputs.to(self._device)).pooler_output.float().cpu().numpy()
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def audio(self, clips: list[np.ndarray]) -> np.ndarray:
        """One unit vector per clip (see `to_clap_rate`). Clips under 10 s are looped by the processor."""
        batches = [clips[i : i + self._batch_size] for i in range(0, len(clips), self._batch_size)]
        return np.vstack(
            [self._vectors(self._model.get_audio_features, self._processor(audio=b, sampling_rate=SAMPLE_RATE, return_tensors="pt")) for b in batches]
        )

    def text(self, sentences: list[str]) -> np.ndarray:
        """One unit vector per sentence. The model was trained on English."""
        return self._vectors(self._model.get_text_features, self._processor(text=sentences, return_tensors="pt", padding=True))
