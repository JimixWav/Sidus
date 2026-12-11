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
from dataclasses import dataclass
from pathlib import Path

from .. import config
from . import fxp, juce_state, xfer
from .base import PresetInfo, RenderProtocol, RenderResult
from .xfer import Container

# Processor keys that only exist when the preset uses the feature, so they are
# missing from the init state. Dropping them would silently lose the tuning or the
# LFO point modulation.
OPTIONAL_PROCESSOR_KEYS = frozenset({"lfoPointModAssignments", "tuningData", "tuningName"})
# Keys that exist in a preset file but belong to neither half.
FILE_ONLY_KEYS = frozenset({"fileType"})
PRESET_SUFFIXES = frozenset({".serumpreset", ".fxp"})
SERUM1_REASON = "Serum 1 preset: Serum 2 cannot load it headless"
EFFECT_REASON = "Serum 2 FX preset: an effect, not an instrument"
_PRESET_LABELS = ("presetName", "presetAuthor", "presetDescription", "presetComment")


class StateRejected(RuntimeError):
    """Serum kept its previous state instead of the requested one."""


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
    return half(processor, OPTIONAL_PROCESSOR_KEYS, {}), half(controller, frozenset(), labels)


def unknown_keys(preset: Container, processor: Container, controller: Container) -> set[str]:
    """Preset keys we would drop. Anything here means the format has moved on."""
    return set(preset.doc) - set(processor.doc) - set(controller.doc) - OPTIONAL_PROCESSOR_KEYS - FILE_ONLY_KEYS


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


@dataclass
class ReadBack:
    """What Serum reports after loading, compared with what was asked."""

    preset_name: str
    expected: int  # explicit parameters in the requested state
    matched: int  # reported back with the same value
    omitted: int  # not reported back: Serum leaves out parameters at their default
    mismatches: dict  # path -> (asked, reported)


class Serum2Host:
    """One Serum 2 instance in a DawDreamer engine.

    Use it only inside a render subprocess: the plugin can crash the interpreter.
    """

    def __init__(self, vst3: str, protocol: RenderProtocol, work_dir: Path):
        import dawdreamer

        self.protocol = protocol
        self.engine = dawdreamer.RenderEngine(protocol.sample_rate, protocol.block_size)
        self.engine.set_bpm(protocol.bpm)
        self.plugin = self.engine.make_plugin_processor("serum2", vst3)
        self.engine.load_graph([(self.plugin, [])])
        self._tmp = work_dir  # state files go here; the caller deletes it
        self._init = self.save()
        self.processor, self.controller = (xfer.parse(blob) for blob in self._init)

    def save(self) -> tuple[bytes, bytes]:
        path = self._tmp / "save.state"
        self.plugin.save_state(str(path))
        halves = juce_state.read(path.read_bytes())
        return halves["IComponent"], halves["IEditController"]

    def load(self, processor: bytes, controller: bytes) -> None:
        path = self._tmp / "load.state"
        path.write_bytes(juce_state.write(processor, controller))
        self.plugin.load_state(str(path))

    def apply_init(self) -> None:
        self.load(*self._init)

    def apply(
        self, processor: Container, controller: Container, raw: tuple[bytes, bytes] | None = None
    ) -> ReadBack:
        """Load a state on top of init and prove Serum accepted both halves."""
        self.apply_init()
        self.load(*(raw or (xfer.build(processor), xfer.build(controller))))
        got_processor, got_controller = (xfer.parse(blob) for blob in self.save())

        name = got_controller.meta.get("presetName", "")
        if name != controller.meta.get("presetName", ""):
            raise StateRejected(f"controller state rejected: Serum still reports {name!r}")
        if got_processor.doc == self.processor.doc and processor.doc != self.processor.doc:
            raise StateRejected("processor state rejected: Serum still holds the init state")
        wanted, got = _params(processor.doc), _params(got_processor.doc)
        reported = wanted.keys() & got.keys()
        mismatches = {k: (wanted[k], got[k]) for k in sorted(reported) if not _same(wanted[k], got[k])}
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

    def render(self):
        """Warm up, play the protocol note, return float32 audio shaped (frames, channels)."""
        p = self.protocol
        self.plugin.clear_midi()
        self.engine.render(p.warmup_s)
        self.plugin.add_midi_note(p.note, p.velocity, 0.0, p.hold_s)
        self.engine.render(p.hold_s + p.release_s)
        return self.engine.get_audio().T.astype("float32")


class Serum2Adapter:
    """Adapter facade. `fl_export` arrives in phase 5."""

    name = "serum2"

    def __init__(self, root: Path | None = None):
        self.root = root or Path(config.load()["serum2"]["presets"])

    def scan(self) -> list[PresetInfo]:
        """Every preset file under the library, without opening any."""

        def fail(error: OSError):
            # os.walk skips unreadable folders by default, and their presets would
            # then look deleted.
            raise error

        found = []
        for directory, _, files in os.walk(self.root, onerror=fail):
            pack, *below = Path(directory).relative_to(self.root).parts or ("",)
            for file in files:
                path = Path(directory, file)
                if path.suffix.lower() in PRESET_SUFFIXES and not file.startswith("."):
                    found.append(PresetInfo(path, path.stem, pack, "/".join(below), path.stat().st_mtime_ns))
        return sorted(found, key=lambda info: info.path)

    def metadata(self, path: Path) -> dict:
        if path.suffix.lower() == ".fxp":
            return {**fxp.read(path.read_bytes()), "tags": [], "status": "unsupported", "status_reason": SERUM1_REASON}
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
        """Render one preset, or the init sound when `path` is None, in a subprocess."""
        from ..render import render_isolated

        return render_isolated(self.name, path, out_path, protocol)
