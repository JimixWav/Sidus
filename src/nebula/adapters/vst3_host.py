"""A VST3 synth loaded without its window, shared by the Serum 1 and Serum 2 hosts."""

from __future__ import annotations

import time
from pathlib import Path

from . import juce_state
from .base import RenderProtocol


class StateRejected(RuntimeError):
    """The synth kept its previous state instead of the requested one."""


class Vst3Host:
    """One plugin instance in a DawDreamer engine.

    Use it only inside a render subprocess: the plugin can crash the interpreter.
    """

    def __init__(self, vst3: str, protocol: RenderProtocol, work_dir: Path):
        import dawdreamer

        self.protocol = protocol
        self.engine = dawdreamer.RenderEngine(protocol.sample_rate, protocol.block_size)
        self.engine.set_bpm(protocol.bpm)
        self.plugin = self.engine.make_plugin_processor("synth", vst3)
        self.engine.load_graph([(self.plugin, [])])
        self._tmp = work_dir  # state files go here; the caller deletes it
        self._init = self.save()

    def save(self) -> dict[str, bytes]:
        """The current state, as {"IComponent": …} plus "IEditController" if the synth has one."""
        path = self._tmp / "save.state"
        self.plugin.save_state(str(path))
        return juce_state.read(path.read_bytes())

    def load(self, component: bytes, controller: bytes | None = None) -> None:
        path = self._tmp / "load.state"
        path.write_bytes(juce_state.write(component, controller))
        self.plugin.load_state(str(path))

    def apply_init(self) -> None:
        self.load(self._init["IComponent"], self._init.get("IEditController"))

    def render(self):
        """Warm up, play the protocol note, return float32 audio shaped (frames, channels)."""
        p = self.protocol
        # Serum 2 finishes loading in the background and reports success before that: on
        # a busy machine, rendering at once can give a wrong sound without any error.
        time.sleep(p.settle_s)
        self.plugin.clear_midi()
        self.engine.render(p.warmup_s)
        self.plugin.add_midi_note(p.note, p.velocity, 0.0, p.hold_s)
        self.engine.render(p.hold_s + p.release_s)
        return self.engine.get_audio().T.astype("float32")
