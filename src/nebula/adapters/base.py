"""Common interface of the synth adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class RenderProtocol:
    sample_rate: int = 44100
    block_size: int = 512
    bpm: float = 120.0
    warmup_s: float = 1.0
    note: int = 48
    velocity: int = 100
    hold_s: float = 2.0
    release_s: float = 2.0


@dataclass
class RenderResult:
    ok: bool
    seconds: float = 0.0
    reason: str = ""
    info: dict = field(default_factory=dict)


class Adapter(Protocol):
    """`scan` and `fl_export` arrive in phases 1 and 5."""

    def metadata(self, path: Path) -> dict: ...

    def render(self, path: Path | None, out_path: Path, protocol: RenderProtocol) -> RenderResult: ...
