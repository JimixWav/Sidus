"""The synths that Sidus can map, and which of them are on this Mac."""

from __future__ import annotations

from pathlib import Path

from . import config
from .adapters import vital
from .adapters.base import Adapter
from .adapters.serum2 import Serum2Adapter

NAMES = ("serum2", "vital")  # the order of the index, the renders and the map


def installed() -> list[Adapter]:
    """The synths of config.toml whose plugin and preset folder are here, Serum 2 first.
    Serum 2's adapter also covers the Serum 1 presets."""
    found: list[Adapter] = []
    serum2 = config.load()["serum2"]
    # An empty path is no synth: Path("") is the current folder, which exists.
    if serum2.get("vst3") and Path(serum2["vst3"]).exists() and serum2.get("presets") and Path(serum2["presets"]).expanduser().is_dir():
        found.append(Serum2Adapter())
    if vital.installed():
        found.append(vital.VitalAdapter())
    if not found:
        raise RuntimeError("neither Serum 2 nor Vital is installed: check config.toml")
    return found


def chosen(names: list[str] | None) -> list[Adapter]:
    """The installed synths among `names`, all of them when `names` is empty."""
    here = installed()
    if names:
        missing = set(names) - {a.name for a in here}
        if missing:
            raise RuntimeError(f"not installed here: {', '.join(sorted(missing))}")
        here = [a for a in here if a.name in names]
    return here
