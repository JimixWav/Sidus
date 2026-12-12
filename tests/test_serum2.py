from pathlib import Path

import numpy as np
import pytest

from sidus import config
from sidus.adapters import serum2, xfer
from sidus.adapters.base import RenderProtocol
from sidus.adapters.xfer import Container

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


def test_optional_keys_go_to_the_half_that_keeps_them():
    """Seen in 94 presets of the library. The wrong half drops them silently."""
    extra = {"killEnvsGracefullyCompat": True, "oscProcessOrderCompat": True, "midiMap": [{"ccNum": 14}], "presetAuthorLocked": True}
    preset = Container(PRESET.meta, {**PRESET.doc, **extra})
    assert serum2.unknown_keys(preset, PROCESSOR, CONTROLLER) == set()
    processor, controller = serum2.split_preset(preset, PROCESSOR, CONTROLLER)
    assert extra.keys() & processor.doc.keys() == {"killEnvsGracefullyCompat", "oscProcessOrderCompat"}
    assert extra.keys() & controller.doc.keys() == {"midiMap", "presetAuthorLocked"}


def test_unknown_keys_are_reported():
    assert serum2.unknown_keys(PRESET, PROCESSOR, CONTROLLER) == set()
    newer = Container(PRESET.meta, {**PRESET.doc, "Wormhole0": {}})
    assert serum2.unknown_keys(newer, PROCESSOR, CONTROLLER) == {"Wormhole0"}


def test_switch_values_compare_across_versions():
    assert serum2._same(1.0, "On") and serum2._same(0.0, "Off")
    assert not serum2._same(0.0, "On") and not serum2._same(0.2, 0.3)


def test_the_conversion_of_old_presets_is_not_a_mismatch():
    knob = "FXRack0/FX/1/FXDistortion/kParamFreq"
    assert serum2._converted(knob, 0.8937820792198181, 0.8362873255857947, 4.0)
    assert not serum2._converted(knob, 0.8937820792198181, 0.8362873255857947, 7.0)
    assert not serum2._converted(knob, 0.8937820792198181, 0.5, 4.0)
    assert not serum2._converted("Filter0/kParamFreq", 0.8937820792198181, 0.8362873255857947, 4.0)


def test_missing_files_are_read_from_what_serum_prints():
    printed = "can't open /Library/My Tables/Untitled (1).wav: 2\nsome other line\n" * 2 + "can't open C:/Kit: 1/Clap.wav: 2\n"
    assert serum2.unopened_files(printed) == ["/Library/My Tables/Untitled (1).wav", "C:/Kit: 1/Clap.wav"]
    assert serum2.unopened_files("") == []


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
    assert audio.shape == (rate * 6, 2) and np.abs(audio).max() > 0.01


def test_fxp_presets_wait_for_serum1_when_it_is_not_installed(tmp_path, monkeypatch):
    from test_fxp import make_fxp

    from sidus.adapters import serum2

    preset = tmp_path / "BA - Old.fxp"
    preset.write_bytes(make_fxp())
    adapter = serum2.Serum2Adapter(tmp_path, None)
    monkeypatch.setattr(serum2, "serum1_installed", lambda: False)
    assert (adapter.metadata(preset)["status"], adapter.metadata(preset)["status_reason"]) == ("unsupported", "Serum 1 is not installed")
    monkeypatch.setattr(serum2, "serum1_installed", lambda: True)
    assert adapter.metadata(preset)["status"] == "indexed"
