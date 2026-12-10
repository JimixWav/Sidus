from pathlib import Path

import numpy as np
import pytest

from nebula import config
from nebula.adapters import serum2, xfer
from nebula.adapters.base import RenderProtocol
from nebula.adapters.xfer import Container

PROCESSOR = Container({"component": "processor", "version": 11.0}, {"component": "processor", "Env0": {}, "LFO0": {}, "version": 11.0})
CONTROLLER = Container(
    {"component": "controller", "presetName": " - Init - "},
    {"component": "controller", "SerumGUI": {}, "LFO0": {}, "presetName": " - Init - ", "version": 11.0},
)
PRESET = Container(
    {"presetName": "Reese", "presetAuthor": "me"},
    {"Env0": {"a": 1}, "LFO0": {"b": 2}, "SerumGUI": {"c": 3}, "tuningName": "just", "fileType": "SerumPreset", "version": 7.0},
)

SAMPLES = sorted((config.data_dir() / "sample" / "serum2").glob("*.SerumPreset"))
needs_samples = pytest.mark.skipif(not SAMPLES, reason="data/sample/serum2 is not available")
needs_plugin = pytest.mark.skipif(not Path(config.load()["serum2"]["vst3"]).exists(), reason="Serum 2 is not installed")


def test_each_half_only_gets_its_own_keys():
    processor, controller = serum2.split_preset(PRESET, PROCESSOR, CONTROLLER)
    assert set(processor.doc) == {"component", "Env0", "LFO0", "tuningName", "version"}
    assert set(controller.doc) == {"component", "SerumGUI", "LFO0", "presetName", "version"}
    assert (processor.doc["component"], controller.doc["component"]) == ("processor", "controller")


def test_split_keeps_the_preset_version_for_migrations():
    processor, controller = serum2.split_preset(PRESET, PROCESSOR, CONTROLLER)
    assert processor.doc["version"] == controller.doc["version"] == 7.0


def test_split_sets_the_name_and_leaves_templates_untouched():
    _, controller = serum2.split_preset(PRESET, PROCESSOR, CONTROLLER)
    assert controller.meta["presetName"] == controller.doc["presetName"] == "Reese"
    assert CONTROLLER.doc["presetName"] == " - Init - "


def test_unknown_keys_are_reported():
    assert serum2.unknown_keys(PRESET, PROCESSOR, CONTROLLER) == set()
    newer = Container(PRESET.meta, {**PRESET.doc, "Wormhole0": {}})
    assert serum2.unknown_keys(newer, PROCESSOR, CONTROLLER) == {"Wormhole0"}


def test_switch_values_compare_across_versions():
    assert serum2._same(1.0, "On") and serum2._same(0.0, "Off")
    assert not serum2._same(0.0, "On") and not serum2._same(0.2, 0.3)


@needs_samples
@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.stem)
def test_sample_presets_decode(path):
    assert serum2.metadata(path)["presetName"]
    assert "Oscillator0" in xfer.parse(path.read_bytes()).doc


@pytest.mark.plugin
@needs_samples
@needs_plugin
def test_real_render_applies_the_preset(tmp_path):
    import soundfile

    path = next(p for p in SAMPLES if "Knife_Edge" in p.stem)
    result = serum2.Serum2Adapter().render(path, tmp_path / "out.wav", RenderProtocol())
    assert result.ok, result.reason
    assert result.info["read_back"]["preset_name"] == "Lead - Knife Edge"
    assert not result.info["read_back"]["mismatches"]
    audio, rate = soundfile.read(tmp_path / "out.wav")
    assert audio.shape == (rate * 4, 2) and np.abs(audio).max() > 0.01
