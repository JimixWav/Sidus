import json
import struct
from pathlib import Path

import numpy as np
import pytest

from sidus import config, index
from sidus.adapters import vital
from sidus.adapters.base import RenderProtocol

SAMPLES = sorted((config.data_dir() / "sample" / "vital").glob("*.vital"))
needs_samples = pytest.mark.skipif(not SAMPLES, reason="data/sample/vital is not available")
needs_plugin = pytest.mark.skipif(not Path(config.load()["vital"]["vst3"]).exists(), reason="Vital is not installed")


def make_preset(style="Bass", author="me", comments="", **settings) -> bytes:
    """A made-up preset: real ones are licensed and stay out of the repository."""
    body = {"author": author, "comments": comments, "macro1": "MACRO 1", "preset_style": style, "synth_version": "1.5.5",
            "settings": {"osc_1_on": 1.0, "osc_1_level": 0.7, "wavetables": [], "modulations": []} | settings}
    return json.dumps(body).encode()


def wrap(chunk: bytes, plugin_id: bytes = b"Vita") -> bytes:
    """What Vital's save_state gives, with the layout observed on 2026-12-12."""
    bank = struct.pack(">4sI4sI4sIII", b"CcnK", 0, b"FBCh", 2, plugin_id, 0x10505, 0, 0) + bytes(124)
    bank += struct.pack(">I", len(chunk)) + chunk
    return b"VstW" + struct.pack(">III", 8, 1, 0) + bank


def test_a_saved_state_unwraps_to_the_preset():
    preset = make_preset()
    assert vital.unwrap(wrap(preset + b"\x00" * 17 + b"JUCEPrivateData")) == preset
    assert vital.read(wrap(preset + b"\x00"))["author"] == "me"


def test_a_bare_preset_is_its_own_state():
    assert vital.unwrap(make_preset() + b"\x00") == make_preset()


@pytest.mark.parametrize("state", [b"", b"VstW", wrap(make_preset(), b"XfsX"), b"CcnK" + bytes(200)])
def test_other_states_are_refused(state):
    with pytest.raises(vital.VitalError):
        vital.unwrap(state)


def test_a_file_without_settings_is_not_a_preset():
    with pytest.raises(vital.VitalError):
        vital.read(b'{"author": "me"}')


def test_only_changed_numbers_are_mismatches():
    wanted = json.loads(make_preset(osc_1_stack_style=9.0))
    got = json.loads(make_preset(osc_1_stack_style=10.0, added_later=0.5))
    got["settings"]["osc_1_level"] += 1e-6
    assert vital.mismatches(wanted, got) == {"osc_1_stack_style": (9.0, 10.0)}
    assert vital.mismatches(wanted, wanted) == {}


def test_versions_compare_as_numbers():
    assert vital.version({"synth_version": "0.9.1"}) < vital.version({"synth_version": "0.10.0"}) < vital.version({"synth_version": "1.5.5"})
    assert vital.version({}) == vital.version({"synth_version": "beta"}) == (0,)


class FakeHost(vital.VitalHost):
    """Vital as seen through its states: `answer` turns the requested preset into what it reports."""

    def __init__(self, answer):
        self.answer, self._init, self.state = answer, {"IComponent": wrap(make_preset("") + b"\x00")}, None

    def apply_init(self):
        self.state = self._init["IComponent"]

    def load(self, component, controller=None):
        self.state = wrap(json.dumps(self.answer(json.loads(component))).encode() + b"\x00")

    def save(self):
        return {"IComponent": self.state}


def preset_file(tmp_path, synth_version, **settings):
    """A preset with as many knobs as the share of conversions needs to mean something."""
    settings = {f"knob_{i}": 0.5 for i in range(40)} | settings
    body = json.loads(make_preset(**settings)) | {"synth_version": synth_version}
    (tmp_path / "p.vital").write_text(json.dumps(body))
    return tmp_path / "p.vital"


def bumped(preset):
    """Vital 1.5.5 renumbering a stack style, as it does for presets of 1.0.0."""
    preset["settings"]["osc_1_stack_style"] += 1
    return preset | {"synth_version": "1.5.5"}


def test_an_old_preset_brought_up_to_date_is_converted_not_wrong(tmp_path):
    read_back = FakeHost(bumped).apply_preset(preset_file(tmp_path, "1.0.0", osc_1_stack_style=9.0))
    assert read_back.mismatches == {} and read_back.converted == {"osc_1_stack_style": (9.0, 10.0)}


def test_a_current_preset_must_come_back_unchanged(tmp_path):
    read_back = FakeHost(bumped).apply_preset(preset_file(tmp_path, "1.5.5", osc_1_stack_style=9.0))
    assert read_back.mismatches == {"osc_1_stack_style": (9.0, 10.0)} and read_back.converted == {}


def test_too_many_changes_are_not_a_conversion(tmp_path):
    def scrambled(preset):
        return preset | {"settings": {k: v + 1 if isinstance(v, float) else v for k, v in preset["settings"].items()}}

    read_back = FakeHost(scrambled).apply_preset(preset_file(tmp_path, "1.0.0"))
    assert len(read_back.mismatches) == read_back.expected == 42 and read_back.converted == {}


def test_a_preset_left_out_is_refused(tmp_path):
    with pytest.raises(vital.StateRejected):
        FakeHost(lambda preset: json.loads(make_preset(""))).apply_preset(preset_file(tmp_path, "1.5.5", osc_1_level=0.2))


def test_the_style_is_the_tag_that_types_the_preset(tmp_path):
    pack = tmp_path / "Pack" / "Presets"
    pack.mkdir(parents=True)
    (pack / "Warm Thing.vital").write_bytes(make_preset("Pad", " Someone ", " soft "))
    (pack / "Snare 01.vital").write_bytes(make_preset(""))
    (pack / "Odd.vital").write_bytes(make_preset("Experiment"))
    (pack / "Broken.vital").write_bytes(b"{not json")
    db = index.connect(tmp_path / "sidus.db")
    index.update(db, vital.VitalAdapter(tmp_path))
    rows = {r["name"]: r for r in db.execute("SELECT * FROM presets")}
    assert {n: (r["category"], r["category_source"]) for n, r in rows.items()} == {
        "Warm Thing": ("pad", "tag"), "Snare 01": ("perc", "name"), "Odd": (None, "none"), "Broken": (None, "none"),
    }
    warm = rows["Warm Thing"]
    assert (warm["plugin"], warm["pack"], warm["folder"], warm["author"], warm["description"]) == ("vital", "Pack", "Presets", "Someone", "soft")
    assert json.loads(warm["tags"]) == ["Pad"]
    assert rows["Broken"]["status"] == "error"


def test_the_scan_takes_vital_presets_only(tmp_path):
    (tmp_path / "Pack" / "Presets").mkdir(parents=True)
    (tmp_path / "Pack" / "Wavetables").mkdir()
    for name in ("Pack/Presets/A.vital", "Pack/Presets/._A.vital", "Pack/Wavetables/T.vitaltable", "Loose.VITAL"):
        (tmp_path / name).write_bytes(make_preset())
    found = vital.VitalAdapter(tmp_path).scan()
    assert [(p.name, p.pack, p.folder) for p in found] == [("Loose", "", ""), ("A", "Pack", "Presets")]


def test_an_empty_library_is_fine_but_a_missing_one_is_not(tmp_path):
    assert vital.VitalAdapter(tmp_path).scan() == []
    with pytest.raises(FileNotFoundError):
        vital.VitalAdapter(tmp_path / "gone").scan()


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.stem)
def test_sample_presets_decode(path):
    assert vital.VitalAdapter(path.parent).metadata(path)["status"] == "indexed"


@pytest.mark.plugin
@needs_samples
@needs_plugin
def test_real_render_applies_the_preset(tmp_path):
    import soundfile

    path = SAMPLES[0]
    result = vital.VitalAdapter(path.parent).render(path, tmp_path / "out.wav", RenderProtocol())
    assert result.ok, result.reason
    read_back = result.info["read_back"]
    assert read_back["expected"] > 700 and not read_back["mismatches"]
    assert read_back["matched"] == read_back["expected"] - len(read_back["converted"])
    audio, rate = soundfile.read(tmp_path / "out.wav")
    assert audio.shape == (rate * 6, 2) and np.abs(audio).max() > 0.001
