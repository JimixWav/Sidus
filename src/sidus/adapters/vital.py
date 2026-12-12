"""Vital: preset metadata and headless host.

A .vital file is the JSON that Vital itself keeps as its state, so it loads as is. What
Vital saves back is wrapped: "VstW" header, then a VST2 bank ("CcnK" … "FBCh", plugin id
"Vita") whose chunk is that JSON, a NUL, and JUCE's own data. Evidence in NOTES.md.

Wavetables and samples live inside the preset: there is no file for Vital to miss.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path

from .. import config
from .base import PresetInfo, RenderProtocol, RenderResult, scan_library
from .vst3_host import StateRejected, Vst3Host

PRESET_SUFFIXES = frozenset({".vital"})
PLUGIN_ID = b"Vita"
# Vital brings presets saved by an older release up to date while loading them: a stack style
# renumbered, a setting gone, a ratio clamped… On the 249 presets of 2026-12-12, at most 5
# settings per preset, and none in a preset of the running release (NOTES.md). More than
# this share of the settings is no longer a conversion.
CONVERTED_SHARE = 0.05
_WRAPPER = struct.Struct(">4sI")  # "VstW", length of the rest of the header
_BANK = struct.Struct(">4sI4sI4sIII124xI")  # "CcnK" … chunk length; the chunk follows


class VitalError(ValueError):
    pass


def unwrap(state: bytes) -> bytes:
    """The preset JSON inside a state that Vital saved. A bare JSON state is returned as is."""
    if state[:1] == b"{":
        return state.split(b"\x00", 1)[0]
    if len(state) < _WRAPPER.size or state[:4] != b"VstW":
        raise VitalError("not a Vital state")
    _, header = _WRAPPER.unpack_from(state)
    bank = state[_WRAPPER.size + header :]
    if len(bank) < _BANK.size:
        raise VitalError("Vital state cut short")
    magic, _, kind, _, plugin_id, *_, length = _BANK.unpack_from(bank)
    if (magic, kind, plugin_id) != (b"CcnK", b"FBCh", PLUGIN_ID):
        raise VitalError(f"unexpected Vital state: {magic!r} {kind!r} {plugin_id!r}")
    return bank[_BANK.size : _BANK.size + length].split(b"\x00", 1)[0]


def read(data: bytes) -> dict:
    """A preset, from its file or from a saved state."""
    preset = json.loads(unwrap(data))
    if not isinstance(preset, dict) or not isinstance(preset.get("settings"), dict):
        raise VitalError("not a Vital preset: no settings")
    return preset


def _numbers(settings: dict) -> dict[str, float]:
    return {k: v for k, v in settings.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def mismatches(wanted: dict, got: dict) -> dict[str, tuple]:
    """Numeric settings that Vital reports with another value than the preset asks for.

    Vital adds the settings that older presets lack, with their default: those are not
    compared."""
    asked, reported = _numbers(wanted["settings"]), _numbers(got["settings"])
    return {
        key: (value, reported.get(key))
        for key, value in sorted(asked.items())
        if key not in reported or abs(value - reported[key]) > 1e-4 * max(1.0, abs(value))
    }


def version(preset: dict) -> tuple[int, ...]:
    """The Vital release that saved a preset, (0,) when it does not say."""
    try:
        return tuple(int(part) for part in str(preset.get("synth_version", "")).split("."))
    except ValueError:
        return (0,)


@dataclass
class ReadBack:
    """What Vital reports after loading, compared with what was asked."""

    style: str
    expected: int  # numeric settings in the preset
    matched: int
    mismatches: dict  # name -> (asked, reported)
    converted: dict  # the same, for a preset that Vital brought up to date on purpose


class VitalHost(Vst3Host):
    def apply_preset(self, path: Path) -> ReadBack:
        """Load a preset on top of init and prove that Vital took it."""
        raw = path.read_bytes()
        wanted = read(raw)
        self.apply_init()
        self.load(raw)
        got, init = read(self.save()["IComponent"]), read(self._init["IComponent"])
        if got["settings"] == init["settings"] and wanted["settings"] != init["settings"]:
            raise StateRejected("Vital kept its previous state")
        differ = mismatches(wanted, got)
        expected = len(_numbers(wanted["settings"]))
        converted = version(wanted) < version(got) and len(differ) <= CONVERTED_SHARE * expected
        return ReadBack(got.get("preset_style", ""), expected, expected - len(differ), {} if converted else differ, differ if converted else {})


def library() -> Path | None:
    """Vital's preset folder from config.toml, None when it is not set."""
    folder = config.load().get("vital", {}).get("presets", "")
    return Path(folder).expanduser() if folder else None


def installed() -> bool:
    vst3, folder = config.load().get("vital", {}).get("vst3", ""), library()
    return bool(vst3) and Path(vst3).exists() and folder is not None and folder.is_dir()


class VitalAdapter:
    """Adapter facade. `fl_export` arrives in phase 5."""

    name = "vital"

    def __init__(self, root: Path | None = None):
        """Without `root`, Vital's own data folder, from config.toml."""
        self.root = root or library()
        if self.root is None:
            raise FileNotFoundError("no Vital preset folder in config.toml")

    def scan(self) -> list[PresetInfo]:
        """Every .vital file. Vital puts each pack in a folder of its own, with its presets in a
        Presets subfolder, beside its wavetables and LFO shapes. A fresh install may have none."""
        return scan_library(self.root, PRESET_SUFFIXES, allow_empty=True)

    def metadata(self, path: Path) -> dict:
        preset = read(path.read_bytes())
        style = str(preset.get("preset_style", "")).strip()
        return {
            "title": str(preset.get("preset_name", "")).strip(),
            "author": str(preset.get("author", "")).strip(),
            "description": str(preset.get("comments", "")).strip(),
            "tags": [style] if style else [],  # Vital's only tag: Bass, Pad, SFX…
            "status": "indexed",
            "status_reason": "",
        }

    def render(self, path: Path | None, out_path: Path, protocol: RenderProtocol) -> RenderResult:
        """Render one preset, or the init sound when `path` is None, in a subprocess."""
        from ..render import render_isolated

        return render_isolated(self.name, path, out_path, protocol)
