"""Access to config.toml."""

from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@cache
def load() -> dict:
    with open(ROOT / "config.toml", "rb") as fh:
        return tomllib.load(fh)


def data_dir() -> Path:
    return ROOT / load()["paths"]["data"]
