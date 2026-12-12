"""Serum 2: preset metadata, plugin state building and headless host.

Serum 2's VST3 state is two XferJson containers, one for the processor and one for
the edit controller. A .SerumPreset is the union of both. A half that receives keys
it does not own is rejected WITHOUT any error and the previous sound stays loaded,
so the preset is split by the key sets of the plugin's own init state, and the state
is read back after loading to prove it was applied.

The split approach was learned from https://github.com/btesser/serum2vital (GPL-3.0);
this is an independent implementation. Differences are explained in NOTES.md.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .. import config
from . import fxp, xfer
from .base import PresetInfo, RenderProtocol, RenderResult
from .vst3_host import StateRejected, Vst3Host
from .xfer import Container

# Keys that only exist when the preset needs them, so they are missing from the init
# state. Dropping them would silently lose a tuning, a modulation, or the switches that
# make Serum play a preset the way an older release did. Each one belongs to the half
# that still holds it when the state is read back.
OPTIONAL_PROCESSOR_KEYS = frozenset(
    {
        "clampMasterTuningModulation",
        "forceMonoVelocityLegato",
        "granularUnisonModOscCompat",
        "killEnvsGracefullyCompat",
        "lfoPointModAssignments",
        "noteCurveTuningCompat",
        "oscProcessOrderCompat",
        "tuningData",
        "tuningName",
    }
)
OPTIONAL_CONTROLLER_KEYS = frozenset({"midiMap", "presetAuthorLocked"})
# Keys that exist in a preset file but belong to neither half.
FILE_ONLY_KEYS = frozenset({"fileType"})
# Serum 2.1.5 rescaled this knob. It converts presets older than document version 7 while
# loading them, always by the same ratio: that is not a loading error.
_RESCALED_PARAM, _RESCALED_BEFORE, _RESCALED_RATIO = "FXDistortion/kParamFreq", 7, 0.93567
PRESET_SUFFIXES = frozenset({".serumpreset", ".fxp"})
SERUM1_PACK = "Serum 1 Factory"  # Serum 1's own library is split by type, not by pack
EFFECT_REASON = "Serum 2 FX preset: an effect, not an instrument"
_HALVES = ("IComponent", "IEditController")  # processor, controller
_PRESET_LABELS = ("presetName", "presetAuthor", "presetDescription", "presetComment")


def metadata(path: Path) -> dict:
    with open(path, "rb") as fh:
        return xfer.read_meta(fh.read())


def split_preset(preset: Container, processor: Container, controller: Container) -> tuple[Container, Container]:
    """Split a .SerumPreset using the plugin's init halves as templates.

    `version` in the documents must stay the preset's own: Serum uses it to migrate
    presets saved by older releases.
    """

    def half(template: Container, optional: frozenset[str], labels: dict) -> Container:
        doc = dict(template.doc)
        for key in template.doc.keys() | optional:
            if key != "component" and key in preset.doc:
                doc[key] = preset.doc[key]
        doc.update({k: v for k, v in labels.items() if k in doc})
        return Container({**template.meta, **labels}, doc)

    labels = {key: preset.meta.get(key, "") for key in _PRESET_LABELS}
    return half(processor, OPTIONAL_PROCESSOR_KEYS, {}), half(controller, OPTIONAL_CONTROLLER_KEYS, labels)


def unknown_keys(preset: Container, processor: Container, controller: Container) -> set[str]:
    """Preset keys we would drop. Anything here means the format has moved on."""
    optional = OPTIONAL_PROCESSOR_KEYS | OPTIONAL_CONTROLLER_KEYS
    return set(preset.doc) - set(processor.doc) - set(controller.doc) - optional - FILE_ONLY_KEYS


def _params(node, prefix: str = "") -> dict[str, object]:
    """Every explicit `plainParams` value, keyed by its path in the document."""
    found: dict[str, object] = {}
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for key, value in items:
        if key == "plainParams" and isinstance(value, dict):
            found.update({f"{prefix}{name}": v for name, v in value.items()})
        elif isinstance(value, dict) or (isinstance(value, list) and value and isinstance(value[0], dict)):
            found.update(_params(value, f"{prefix}{key}/"))
    return found


def _same(a, b) -> bool:
    # Older presets store switches as 0.0 / 1.0, Serum 2.1.5 writes "Off" / "On".
    a, b = ({"Off": 0.0, "On": 1.0}.get(v, v) if isinstance(v, str) else v for v in (a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-3 * max(1.0, abs(a), abs(b))
    return a == b


def _converted(path: str, asked, reported, version: float) -> bool:
    """Did Serum itself convert this value, on purpose, because the preset is old?"""
    return path.endswith(_RESCALED_PARAM) and version < _RESCALED_BEFORE and abs(asked * _RESCALED_RATIO - reported) <= 1e-3


def unopened_files(stderr: str) -> list[str]:
    """Wavetables and samples that Serum 2 looked for and did not find.

    Its state does not tell, it only prints `can't open <path>: 2`, sometimes twice."""
    return sorted(set(re.findall(r"^can't open (.+): \d+$", stderr, re.MULTILINE)))


@dataclass
class ReadBack:
    """What Serum reports after loading, compared with what was asked."""

    preset_name: str
    expected: int  # explicit parameters in the requested state
    matched: int  # reported back with the same value
    omitted: int  # not reported back: Serum leaves out parameters at their default
    mismatches: dict  # path -> (asked, reported)


class Serum2Host(Vst3Host):
    def __init__(self, vst3: str, protocol: RenderProtocol, work_dir: Path):
        super().__init__(vst3, protocol, work_dir)
        self.processor, self.controller = (xfer.parse(self._init[half]) for half in _HALVES)

    def apply(
        self, processor: Container, controller: Container, raw: tuple[bytes, bytes] | None = None
    ) -> ReadBack:
        """Load a state on top of init and prove Serum accepted both halves."""
        self.apply_init()
        self.load(*(raw or (xfer.build(processor), xfer.build(controller))))
        saved = self.save()
        got_processor, got_controller = (xfer.parse(saved[half]) for half in _HALVES)

        name = got_controller.meta.get("presetName", "")
        if name != controller.meta.get("presetName", ""):
            raise StateRejected(f"controller state rejected: Serum still reports {name!r}")
        if got_processor.doc == self.processor.doc and processor.doc != self.processor.doc:
            raise StateRejected("processor state rejected: Serum still holds the init state")
        optional = OPTIONAL_PROCESSOR_KEYS | OPTIONAL_CONTROLLER_KEYS
        lost = (optional & (processor.doc.keys() | controller.doc.keys())) - got_processor.doc.keys() - got_controller.doc.keys()
        if lost:
            raise StateRejected(f"Serum dropped {sorted(lost)}")
        wanted, got = _params(processor.doc), _params(got_processor.doc)
        reported = wanted.keys() & got.keys()
        version = processor.doc.get("version", 0)
        mismatches = {
            k: (wanted[k], got[k])
            for k in sorted(reported)
            if not _same(wanted[k], got[k]) and not _converted(k, wanted[k], got[k], version)
        }
        return ReadBack(
            preset_name=name,
            expected=len(wanted),
            matched=len(reported) - len(mismatches),
            omitted=len(wanted) - len(reported),
            mismatches=mismatches,
        )

    def apply_preset(self, path: Path) -> ReadBack:
        preset = xfer.parse(path.read_bytes())
        unknown = unknown_keys(preset, self.processor, self.controller)
        if unknown:
            raise StateRejected(f"unknown preset keys, they would be lost: {sorted(unknown)}")
        return self.apply(*split_preset(preset, self.processor, self.controller))

    def apply_fst(self, path: Path) -> ReadBack:
        """Load the exact state FL Studio saved in a .fst channel preset."""
        (processor, raw_processor), (controller, raw_controller) = xfer.find_all(path.read_bytes())
        return self.apply(processor, controller, raw=(raw_processor, raw_controller))


def serum1_installed() -> bool:
    vst3 = config.load()["serum1"]["vst3"]
    return bool(vst3) and Path(vst3).exists()


def _scan(root: Path, pack: str | None = None) -> list[PresetInfo]:
    """Preset files under one library. Without `pack`, the top folders are the packs."""

    def fail(error: OSError):
        # os.walk skips unreadable folders by default, and their presets would then
        # look deleted.
        raise error

    found = []
    for directory, _, files in os.walk(root, onerror=fail):
        parts = Path(directory).relative_to(root).parts
        top, below = (pack, parts) if pack else (parts[0] if parts else "", parts[1:])
        for file in files:
            path = Path(directory, file)
            if path.suffix.lower() in PRESET_SUFFIXES and not file.startswith("."):
                found.append(PresetInfo(path, path.stem, top, "/".join(below), path.stat().st_mtime_ns))
    if not found:
        raise FileNotFoundError(f"no preset in {root}: is the library still there?")
    return sorted(found, key=lambda info: info.path)


class Serum2Adapter:
    """Adapter facade. `fl_export` arrives in phase 5."""

    name = "serum2"

    def __init__(self, root: Path | None = None, serum1_root: Path | None = None):
        """Without arguments, use both libraries of config.toml."""
        if root is None:
            settings = config.load()
            root, serum1_root = Path(settings["serum2"]["presets"]), settings["serum1"]["presets"]
            serum1_root = Path(serum1_root) if serum1_root else None  # empty: Serum 1 is not installed
        self.root, self.serum1_root = root, serum1_root

    def scan(self) -> list[PresetInfo]:
        """Every preset file of the Serum 2 library, then of Serum 1's, without opening any."""
        return _scan(self.root) + (_scan(self.serum1_root, SERUM1_PACK) if self.serum1_root else [])

    def metadata(self, path: Path) -> dict:
        if path.suffix.lower() == ".fxp":
            # Only Serum 1 plays these: without it, they stay off the map.
            playable = serum1_installed()
            return {**fxp.read(path.read_bytes()), "tags": [], "status": "indexed" if playable else "unsupported",
                    "status_reason": "" if playable else "Serum 1 is not installed"}
        header = metadata(path)
        is_effect = header.get("product") == "Serum2FX"
        return {
            "title": header.get("presetName", ""),
            "author": header.get("presetAuthor", "").strip(),
            "description": header.get("presetDescription", "").strip(),
            "tags": header.get("tags", []),
            "status": "unsupported" if is_effect else "indexed",
            "status_reason": EFFECT_REASON if is_effect else "",
        }

    def render(self, path: Path | None, out_path: Path, protocol: RenderProtocol) -> RenderResult:
        """Render one preset, or the init sound when `path` is None, in a subprocess.

        The library also holds Serum 1 presets, which only Serum 1 can play headless."""
        from ..render import render_isolated

        is_serum1 = path is not None and path.suffix.lower() == ".fxp"
        result = render_isolated("serum1" if is_serum1 else self.name, path, out_path, protocol)
        if path and result.ok and not is_serum1:  # Serum 1 reports its own lost files
            result.info["read_back"]["lost_files"] = unopened_files(result.info["stderr"])
        return result
