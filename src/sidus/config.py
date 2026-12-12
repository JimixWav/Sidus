"""Access to config.toml.

config.toml and the data live in the Sidus home: $SIDUS_HOME, which the installed plug-in
sets to ~/Library/Application Support/Sidus, or else the project folder (development).
"""

from __future__ import annotations

import os
import tomllib
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the project, when running from its folder


def home() -> Path:
    return Path(os.environ["SIDUS_HOME"]) if os.environ.get("SIDUS_HOME") else ROOT


@cache
def load() -> dict:
    with open(home() / "config.toml", "rb") as fh:
        return tomllib.load(fh)


def data_dir() -> Path:
    return home() / load()["paths"]["data"]
