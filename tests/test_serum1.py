from pathlib import Path

import pytest

from nebula import config, render
from nebula.adapters.base import RenderProtocol, RenderResult
from nebula.adapters.serum2 import Serum2Adapter

SAMPLES = config.data_dir() / "sample" / "serum2"
CURRENT = SAMPLES / "RKU_BT6_bass_lead_reese_sawz.fxp"
OLD_LAYOUT = SAMPLES / "tp_mdbe_serum_bass_simple_sub.fxp"
needs_serum1 = pytest.mark.skipif(
    not (CURRENT.exists() and Path(config.load()["serum1"]["vst3"]).exists()), reason="Serum 1 or data/sample is not available"
)


@pytest.mark.parametrize(
    "path, plugin",
    [(Path("a.fxp"), "serum1"), (Path("a.FXP"), "serum1"), (Path("a.SerumPreset"), "serum2"), (Path("a.serumpreset"), "serum2"), (None, "serum2")],
)
def test_each_format_goes_to_the_synth_that_can_play_it(path, plugin, monkeypatch, tmp_path):
    used = []
    info = {"read_back": {}, "stderr": ""}
    monkeypatch.setattr(render, "render_isolated", lambda name, *_: used.append(name) or RenderResult(True, info=info))
    Serum2Adapter(root=tmp_path).render(path, tmp_path / "out.wav", RenderProtocol())
    assert used == [plugin]


@pytest.mark.plugin
@needs_serum1
@pytest.mark.parametrize("path", [CURRENT, OLD_LAYOUT], ids=["current-layout", "old-layout"])
def test_real_render_applies_the_preset(path, tmp_path):
    import soundfile

    init, out = tmp_path / "init.wav", tmp_path / "out.wav"
    assert render.render_isolated("serum1", None, init, RenderProtocol()).ok
    result = Serum2Adapter().render(path, out, RenderProtocol())
    assert result.ok, result.reason
    assert result.info["read_back"]["lost_files"] == []
    audio, rate = soundfile.read(out)
    assert audio.shape == (rate * 6, 2) and abs(audio).max() > 0.01
    assert abs(audio - soundfile.read(init)[0]).max() > 0.01


@pytest.mark.plugin
@needs_serum1
def test_a_preset_for_another_plugin_is_a_failed_render(tmp_path):
    foreign = bytearray(CURRENT.read_bytes())
    foreign[16:20] = b"cjs3"
    (tmp_path / "x.fxp").write_bytes(foreign)
    result = Serum2Adapter().render(tmp_path / "x.fxp", tmp_path / "out.wav", RenderProtocol())
    assert not result.ok and "another plugin" in result.reason
