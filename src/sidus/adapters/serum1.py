"""Serum 1: headless host for the .fxp presets that Serum 2 refuses to load.

The chunk of a .fxp is, byte for byte, the state that Serum 1's VST3 expects, so there
is nothing to convert. See NOTES.md for the evidence and the two known limits: an
embedded tuning is ignored, and a noise file that is not on the disk stays silent.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import fxp
from .vst3_host import StateRejected, Vst3Host


@dataclass
class ReadBack:
    """What Serum 1 reports after loading."""

    lost_files: list[str]  # wavetables or noises the preset names but Serum 1 did not find


class Serum1Host(Vst3Host):
    def apply_preset(self, path: Path) -> ReadBack:
        """Load a preset on top of init and prove that Serum 1 accepted it."""
        chunk = fxp.chunk(path.read_bytes())
        self.apply_init()
        self.load(chunk)
        wanted, got, init = (fxp.inflate(c) for c in (chunk, self.save()["IComponent"], self._init["IComponent"]))
        # Old presets come back in the current, longer layout: compare named fields only.
        if (got == init and wanted != init) or fxp.texts(got) != fxp.texts(wanted):
            raise StateRejected("Serum 1 kept its previous state")
        files = zip(fxp.source_files(wanted), fxp.source_files(got))
        return ReadBack(lost_files=[asked for asked, reported in files if asked and not reported])
