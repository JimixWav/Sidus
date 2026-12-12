"""The VST3 plug-in in plugin/: its C++ unit tests, and the built bundle loaded by a host.

Build it first with `.venv/bin/python scripts/plugin.py build`; without a build these tests
are skipped, not failed."""

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plugin  # noqa: E402  scripts/plugin.py

needs_build = pytest.mark.skipif(not plugin.BUILT.is_dir(), reason="plug-in not built: scripts/plugin.py build")


@pytest.mark.skipif(not plugin.TESTS.exists(), reason="plug-in tests not built: scripts/plugin.py build")
def test_cpp_unit_tests_pass():
    result = subprocess.run([plugin.TESTS], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout[-3000:]
    assert "PASSED" in result.stdout


def test_the_page_calls_only_functions_that_the_plugin_registers():
    registered = set(re.findall(r'withNativeFunction \("(\w+)"', (ROOT / "plugin/src/PluginEditor.cpp").read_text()))
    bridge = (ROOT / "plugin/ui/bridge.js").read_text()
    listed = set(re.findall(r'"(\w+)"', re.search(r"for \(const name of \[(.*?)\]\)", bridge, re.S).group(1)))
    assert listed == registered


def test_installation_writes_only_our_bundle():
    assert plugin.INSTALLED == Path.home() / "Library/Audio/Plug-Ins/VST3/Sidus.vst3"
    assert plugin.BUILT.name == plugin.INSTALLED.name


HOST = textwrap.dedent(
    """
    import json, sys
    import dawdreamer as dd
    import numpy as np
    path, state = sys.argv[1], sys.argv[2]
    engine = dd.RenderEngine(48000, 512)
    synth = engine.make_plugin_processor("sidus", path)
    names = [synth.get_parameter_name(i) for i in range(synth.get_plugin_parameter_size())]
    engine.load_graph([(synth, [])])
    engine.render(1.0)
    audio = engine.get_audio()
    volume = names.index("Volume")
    synth.set_parameter(volume, 0.25)
    synth.save_state(state)
    again = engine.make_plugin_processor("again", path)
    again.load_state(state)
    print(json.dumps({"names": names, "channels": audio.shape[0], "peak": float(np.abs(audio).max()),
                      "restored": again.get_parameter(names.index("Volume"))}))
    """
)


@pytest.mark.plugin
@needs_build
def test_the_vst3_loads_in_a_host_stays_silent_and_keeps_its_volume(tmp_path):
    result = subprocess.run([sys.executable, "-c", HOST, plugin.BUILT, tmp_path / "state"], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr[-3000:]
    found = json.loads(result.stdout.strip().splitlines()[-1])
    assert "Volume" in found["names"]
    assert found["channels"] == 2
    assert found["peak"] == 0.0  # no preview asked: silence
    assert found["restored"] == pytest.approx(0.25, abs=1e-3)
