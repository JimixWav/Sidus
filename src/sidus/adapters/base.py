"""Common interface of the synth adapters."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class RenderProtocol:
    sample_rate: int = 44100
    block_size: int = 512
    bpm: float = 120.0
    settle_s: float = 0.5  # real time, not audio time
    warmup_s: float = 1.0
    note: int = 48
    velocity: int = 100
    hold_s: float = 2.0
    release_s: float = 4.0


@dataclass
class RenderResult:
    ok: bool
    seconds: float = 0.0
    reason: str = ""
    info: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PresetInfo:
    """A preset file found by `scan`, before it is opened."""

    path: Path
    name: str  # file name without extension: what the synth's own browser shows
    pack: str  # first folder under the preset root, "" at the root itself
    folder: str  # path below the pack, "" when directly in it
    mtime_ns: int


class NotAPreset(ValueError):
    """The file belongs to another plugin: it must stay out of the index."""


class Adapter(Protocol):
    """`fl_export` arrives in phase 5."""

    name: str

    def scan(self) -> list[PresetInfo]:
        """Every preset file. Must raise rather than return a partial list: the index
        marks what is not listed as missing."""
        ...

    def metadata(self, path: Path) -> dict:
        """title, author, description, tags, status and status_reason."""
        ...

    def render(self, path: Path | None, out_path: Path, protocol: RenderProtocol) -> RenderResult: ...


def scan_library(root: Path, suffixes: frozenset[str], pack: str | None = None, *, allow_empty: bool = False) -> list[PresetInfo]:
    """Preset files under one library, by lower-case suffix. Without `pack`, the top folders
    are the packs. An empty library raises unless `allow_empty`: it usually means a library
    that moved, and its presets would then look deleted."""

    def fail(error: OSError):
        # os.walk skips unreadable folders by default, and their presets would then
        # look deleted.
        raise error

    if not root.is_dir():
        raise FileNotFoundError(f"preset folder not found: {root}")
    found = []
    for directory, _, files in os.walk(root, onerror=fail):
        parts = Path(directory).relative_to(root).parts
        top, below = (pack, parts) if pack else (parts[0] if parts else "", parts[1:])
        for file in files:
            path = Path(directory, file)
            if path.suffix.lower() in suffixes and not file.startswith("."):
                found.append(PresetInfo(path, path.stem, top, "/".join(below), path.stat().st_mtime_ns))
    if not found and not allow_empty:
        raise FileNotFoundError(f"no preset in {root}: is the library still there?")
    return sorted(found, key=lambda info: info.path)
