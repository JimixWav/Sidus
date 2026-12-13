import pytest

from sidus import config, synths


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """A Mac with the plugins and libraries that `have` lists."""
    settings = config.load()

    def have(*names):
        fake = {**settings}
        fake["serum2"] = {**settings["serum2"], "vst3": str(tmp_path / "Serum2.vst3"), "presets": str(tmp_path / "Serum")}
        fake["vital"] = {"vst3": str(tmp_path / "Vital.vst3"), "presets": str(tmp_path / "Vital")}
        for name in names:
            folder = {"serum2": "Serum2.vst3", "serum2 presets": "Serum", "vital": "Vital.vst3", "vital presets": "Vital"}[name]
            (tmp_path / folder).mkdir(exist_ok=True)
        monkeypatch.setattr(config, "load", lambda: fake)
        return fake

    return have


def test_both_synths_serum_first(mac):
    mac("serum2", "serum2 presets", "vital", "vital presets")
    assert [a.name for a in synths.installed()] == ["serum2", "vital"]
    assert [a.name for a in synths.chosen(["vital"])] == ["vital"]


def test_vital_needs_its_preset_folder(mac):
    mac("serum2", "serum2 presets", "vital")
    assert [a.name for a in synths.installed()] == ["serum2"]
    with pytest.raises(RuntimeError, match="vital"):
        synths.chosen(["vital"])


def test_vital_alone_is_enough(mac):
    mac("vital", "vital presets")
    assert [a.name for a in synths.installed()] == ["vital"]


def test_serum_alone_is_enough_with_its_presets(mac):
    mac("serum2", "serum2 presets")
    assert [a.name for a in synths.installed()] == ["serum2"]


def test_serum_without_its_preset_folder_is_left_out(mac):
    mac("serum2", "vital", "vital presets")
    assert [a.name for a in synths.installed()] == ["vital"]


def test_an_empty_path_is_no_synth(mac):
    """Path("") is the current folder, which exists: the settings of an absent synth are empty."""
    fake = mac("serum2 presets", "vital", "vital presets")
    fake["serum2"]["vst3"] = ""
    fake["vital"]["presets"] = ""
    with pytest.raises(RuntimeError, match="neither"):
        synths.installed()


def test_no_synth_at_all_is_an_error(mac):
    mac()
    with pytest.raises(RuntimeError, match="neither"):
        synths.installed()
