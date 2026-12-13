"""The first launch of the installed plug-in (sidus.setup), without the network."""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import pytest

from sidus import config, progress, setup

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def fresh_settings():
    """config.load() is cached: these tests point it at other homes."""
    config.load.cache_clear()
    yield
    config.load.cache_clear()


def test_settings_lines_replaced_in_their_section_only():
    template = '# top\n[a]\nx = "old"  # kept? no: replaced\ny = 1\n\n[b]\nx = "other"\nlist = [\n    "one",\n    "two",\n]\nafter = true\n'
    text = setup.render_config(template, {("a", "x"): 'new "quoted"', ("b", "list"): ["/p q", "é"]})
    parsed = tomllib.loads(text)
    assert parsed == {"a": {"x": 'new "quoted"', "y": 1}, "b": {"x": "other", "list": ["/p q", "é"], "after": True}}
    assert text.startswith("# top\n")


def test_settings_key_missing_from_the_template_is_an_error():
    with pytest.raises(ValueError, match="not in the default settings"):
        setup.render_config("[a]\nx = 1\n", {("a", "y"): "z"})


def test_preset_folders_outside_the_protected_ones_are_added(tmp_path):
    protected = setup.protected([str(tmp_path / "mine"), "/Library/Audio/Presets/Xfer Records/Serum 2 Presets/Presets", ""],
                                ["/Library/Audio", "~/Library/Audio"])
    assert protected == ["/Library/Audio", "~/Library/Audio", str(tmp_path / "mine")]


def _install_dir(tmp_path: Path) -> Path:
    install = tmp_path / "install"
    install.mkdir()
    (install / "config.default.toml").write_text((ROOT / "config.toml").read_text())
    return install


def test_first_settings_from_the_project_defaults(tmp_path, monkeypatch):
    home, install = tmp_path / "home", _install_dir(tmp_path)
    monkeypatch.setenv("SIDUS_HOME", str(home))
    args = argparse.Namespace(presets="/Volumes/Sons/Serum 2", serum2_vst3="/Library/Audio/Plug-Ins/VST3/Serum2.vst3",
                              serum1_presets="", serum1_vst3="", vital_vst3="", vital_presets="")
    setup.write_config(home, setup.settings_text(install, args))
    settings = config.load()
    assert config.home() == home and config.data_dir() == home / "data"
    assert settings["serum2"]["presets"] == "/Volumes/Sons/Serum 2"
    assert settings["serum1"] == {"vst3": "", "presets": ""}
    assert settings["vital"] == {"vst3": "", "presets": ""}  # no Vital on this Mac
    assert settings["safety"]["read_only"][-1] == "/Volumes/Sons/Serum 2"
    assert settings["analysis"] == tomllib.loads((ROOT / "config.toml").read_text())["analysis"]


def test_vital_found_by_the_plugin_joins_the_settings(tmp_path, monkeypatch):
    home, install = tmp_path / "home", _install_dir(tmp_path)
    monkeypatch.setenv("SIDUS_HOME", str(home))
    args = argparse.Namespace(presets="/Volumes/Sons/Serum 2", serum2_vst3="/Library/Audio/Plug-Ins/VST3/Serum2.vst3",
                              serum1_presets="", serum1_vst3="",
                              vital_vst3="/Library/Audio/Plug-Ins/VST3/Vital.vst3", vital_presets="/Volumes/Sons/Vital")
    setup.write_config(home, setup.settings_text(install, args))
    settings = config.load()
    assert settings["vital"] == {"vst3": "/Library/Audio/Plug-Ins/VST3/Vital.vst3", "presets": "/Volumes/Sons/Vital"}
    assert settings["safety"]["read_only"][-2:] == ["/Volumes/Sons/Serum 2", "/Volumes/Sons/Vital"]
    # Vital's usual folders are protected already, and not twice.
    args.vital_presets = "~/Music/Vital"
    settings = tomllib.loads(setup.settings_text(install, args))
    assert settings["safety"]["read_only"].count("~/Music/Vital") == 1
    # Half of Vital is no Vital.
    args.vital_vst3 = ""
    assert tomllib.loads(setup.settings_text(install, args))["vital"] == {"vst3": "", "presets": ""}


def _found(**synths):
    """The options of sidus.setup as the plug-in passes them: every synth, empty when absent."""
    values = {o: "" for o in setup.SYNTH_OPTIONS} | {"presets": None} | synths
    return argparse.Namespace(**values)


def test_vital_alone_is_enough(tmp_path):
    install = _install_dir(tmp_path)
    settings = tomllib.loads(setup.settings_text(install, _found(vital_vst3="/V/Vital.vst3", vital_presets="/Sons/Vital")))
    assert settings["vital"] == {"vst3": "/V/Vital.vst3", "presets": "/Sons/Vital"}
    assert settings["serum2"]["vst3"] == "" and settings["serum2"]["presets"] == ""


def test_neither_synth_is_no_map(tmp_path):
    install = _install_dir(tmp_path)
    with pytest.raises(setup.NoSynth):
        setup.settings_text(install, _found())
    with pytest.raises(setup.NoSynth):  # Serum 2 without a preset folder is no better
        setup.settings_text(install, _found(serum2_vst3="/S/Serum2.vst3"))


def test_each_refresh_follows_the_synths_and_keeps_the_chosen_folder(tmp_path):
    install = _install_dir(tmp_path)
    first = setup.settings_text(install, _found(serum2_vst3="/S/Serum2.vst3", presets="/Sons/Serum 2"))
    assert tomllib.loads(first)["vital"]["vst3"] == ""
    # Vital installed later (or a 0.1.x install): it joins; the Serum 2 folder the user chose stays.
    later = tomllib.loads(setup.settings_text(install, _found(serum2_vst3="/S/Serum2.vst3", vital_vst3="/V/Vital.vst3",
                                                                vital_presets="/Sons/Vital"), first))
    assert (later["serum2"]["vst3"], later["serum2"]["presets"]) == ("/S/Serum2.vst3", "/Sons/Serum 2")
    assert later["vital"] == {"vst3": "/V/Vital.vst3", "presets": "/Sons/Vital"}
    # Serum 2 removed: no path, but its folder is kept for when it comes back.
    gone = tomllib.loads(setup.settings_text(install, _found(vital_vst3="/V/Vital.vst3", vital_presets="/Sons/Vital"), first))
    assert (gone["serum2"]["vst3"], gone["serum2"]["presets"]) == ("", "/Sons/Serum 2")
    # Nothing said (by hand): the saved settings stay.
    assert setup.settings_text(install, argparse.Namespace(presets=None, **{o: None for o in setup.SYNTH_OPTIONS}), first) == first


def test_without_sidus_home_the_project_is_home(monkeypatch):
    monkeypatch.delenv("SIDUS_HOME", raising=False)
    assert config.home() == ROOT


class _Files(http.server.SimpleHTTPRequestHandler):
    """Serves a folder, honouring "Range: bytes=N-" like Hugging Face does."""

    def log_message(self, *args):
        pass

    def send_head(self):
        asked = self.headers.get("Range")
        path = Path(self.translate_path(self.path))
        if not asked or not path.is_file():
            return super().send_head()
        start = int(asked.removeprefix("bytes=").rstrip("-"))
        data = path.read_bytes()
        self.send_response(206)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        handle = open(path, "rb")
        handle.seek(start)
        return handle


@pytest.fixture
def server(tmp_path):
    served = tmp_path / "served"
    served.mkdir()
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Files, directory=str(served)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield served, f"http://127.0.0.1:{httpd.server_address[1]}/"
    httpd.shutdown()


def test_download_carries_on_from_a_partial_file_and_checks_the_hash(tmp_path, server):
    served, url = server
    data = os.urandom(3_000_000)
    (served / "model.bin").write_bytes(data)
    target = tmp_path / "model.bin"
    target.with_name("model.bin.partial").write_bytes(data[:1_000_000])  # a download cut short
    seen = []
    setup.fetch(url + "model.bin", target, len(data), hashlib.sha256(data).hexdigest(), seen.append)
    assert target.read_bytes() == data and not target.with_name("model.bin.partial").exists()
    assert seen[0] > 1_000_000 and seen[-1] == len(data), "counted from where it carried on"


def test_damaged_download_is_thrown_away(tmp_path, server):
    served, url = server
    (served / "model.bin").write_bytes(b"not the model")
    with pytest.raises(RuntimeError, match="damaged"):
        setup.fetch(url + "model.bin", tmp_path / "model.bin", 13, "0" * 64)
    assert not list(tmp_path.glob("model.bin*"))


class _Recorder:
    def __init__(self):
        self.fields = {}

    def update(self, often=False, **fields):
        self.fields.update(fields)


def test_model_downloaded_once(tmp_path, server, monkeypatch):
    served, url = server
    home, install = tmp_path / "home", _install_dir(tmp_path)
    monkeypatch.setenv("SIDUS_HOME", str(home))
    (home).mkdir()
    (home / "config.toml").write_text((ROOT / "config.toml").read_text())
    files = {"config.json": b"{}", "weights.bin": os.urandom(200_000)}
    for name, data in files.items():
        (served / name).write_bytes(data)
    manifest = {"folder": "models/clap", "base_url": url,
                "files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()]}
    (install / "model.json").write_text(json.dumps(manifest))
    status, lines = _Recorder(), []
    setup.install_model(install, status, lines.append)
    assert (home / "data/models/clap/weights.bin").read_bytes() == files["weights.bin"]
    assert status.fields == {"step": "model", "done": 200_002, "total": 200_002}
    (served / "weights.bin").unlink()  # a second run must not download anything
    setup.install_model(install, _Recorder(), lines.append)
    assert lines[-1] == "model: already there"


def _run_setup(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "SIDUS_HOME": str(tmp_path / "home")}
    return subprocess.run([sys.executable, "-m", "sidus.setup", "--install-dir", str(_install_dir(tmp_path)), *args],
                          capture_output=True, text=True, env=env, timeout=60)


def test_a_later_refresh_needs_the_first_launch_first(tmp_path):
    result = _run_setup(tmp_path)
    assert result.returncode != 0 and "first launch needs the synths found" in result.stderr


def test_a_first_launch_with_no_synth_writes_nothing(tmp_path):
    result = _run_setup(tmp_path, "--serum2-vst3", "", "--vital-vst3", "", "--vital-presets", "")
    assert result.returncode != 0 and "neither Serum 2 nor Vital" in result.stderr and "Traceback" not in result.stderr
    assert not (tmp_path / "home").exists()


def test_busy_while_a_refresh_holds_the_lock(tmp_path):
    lock_path = tmp_path / "home/data/plugin/refresh.lock"
    held = progress.lock(lock_path)
    assert held is not None
    result = _run_setup(tmp_path, "--serum2-vst3", str(tmp_path / "Serum2.vst3"), "--presets", str(tmp_path))
    assert result.returncode == 3, result.stderr
    held.close()


def test_a_second_first_launch_writes_nothing(tmp_path):
    """Two clicks in a row: the second setup leaves before touching the settings of the first."""
    lock_path = tmp_path / "home/data/plugin/refresh.lock"
    held = progress.lock(lock_path)
    result = _run_setup(tmp_path, "--serum2-vst3", str(tmp_path / "Serum2.vst3"), "--presets", str(tmp_path))
    assert result.returncode == 3 and "Traceback" not in result.stderr, result.stderr
    assert sorted(p.name for p in (tmp_path / "home").rglob("*") if p.is_file()) == ["refresh.lock"]
    held.close()



def test_the_package_runs_on_the_standard_library_alone(tmp_path):
    """The installer's Python has nothing else: sidus.setup must import without numpy & co."""
    code = "import sys; sys.modules['numpy'] = None; sys.modules['tomlkit'] = None; import sidus.setup"
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)


def test_the_wheel_gets_back_the_name_pip_needs(tmp_path):
    import zipfile

    wheel = tmp_path / "sidus.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("sidus/__init__.py", "")
        archive.writestr("sidus-0.1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
    assert setup.wheel_name(wheel) == "sidus-0.1.0-py3-none-any.whl"


def test_pip_never_sees_the_installers_copy_of_sidus(monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/Library/Application Support/Sidus/sidus.whl")
    monkeypatch.setenv("SIDUS_HOME", "/somewhere")
    env = setup._own_env()
    assert "PYTHONPATH" not in env and env["SIDUS_HOME"] == "/somewhere"


def test_what_an_update_installs():
    old = "LOCK WHEEL 3.12.16 (main, Dec  1 2026) [Clang 20]"
    assert setup.what_to_install(old, "LOCK", "WHEEL", "3.12.16 (main, Dec  1 2026) [Clang 20]") == "nothing"
    assert setup.what_to_install(old, "LOCK", "NEW", "3.12.16 (main, Dec  1 2026) [Clang 20]") == "package"
    assert setup.what_to_install(old, "OTHER", "NEW", "3.12.16 (main, Dec  1 2026) [Clang 20]") == "all"
    assert setup.what_to_install(old, "LOCK", "WHEEL", "3.13.1") == "all", "another Python: everything again"
    assert setup.what_to_install(None, "LOCK", "WHEEL", "3.12") == "all"
    assert setup.what_to_install("", "LOCK", "WHEEL", "3.12") == "all"


def _wheel(path, version):
    import zipfile

    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("sidus/__init__.py", f"# {version}")
        archive.writestr(f"sidus-{version}.dist-info/WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")


@pytest.mark.parametrize("libraries_changed", [False, True])
def test_an_update_replaces_the_sidus_package_alone_when_the_libraries_stay(tmp_path, monkeypatch, libraries_changed):
    install, home = tmp_path / "install", tmp_path / "home"
    install.mkdir()
    (install / "requirements.lock").write_text("numpy==2.5.5 --hash=sha256:aa\n")
    _wheel(install / "sidus.whl", "0.2.0")
    venv = home / setup.VENV
    venv.mkdir(parents=True)
    lock_hash = setup._sha256(install / "requirements.lock")
    (venv / setup.DONE_MARK).write_text(f"{'old' if libraries_changed else lock_hash} {setup._sha256(install / 'sidus.whl')} {sys.version}")
    _wheel(install / "sidus.whl", "0.2.1")  # the update

    calls = []

    class Done:
        returncode = 0

    class Pip:
        stdout = iter(["Collecting numpy==2.5.5\n"])
        returncode = 0

        def __init__(self, command, **_):
            calls.append(("libraries", command))

        def wait(self):
            return 0

    def run(command, **_):
        calls.append(("venv" if "venv" in command else "sidus", command))
        return Done()

    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr(setup.subprocess, "Popen", Pip)
    monkeypatch.setattr(setup, "ready", lambda venv: True)
    status = progress.Status(tmp_path / "status.json")
    setup.install_python(install, home, status, lambda text: None)

    kinds = [kind for kind, _ in calls]
    assert kinds == (["venv", "libraries", "sidus"] if libraries_changed else ["sidus"])
    assert calls[-1][1][-2:] == ["--force-reinstall", calls[-1][1][-1]] and calls[-1][1][-1].endswith("sidus-0.2.1-py3-none-any.whl")
    assert (venv / setup.DONE_MARK).read_text() == f"{lock_hash} {setup._sha256(install / 'sidus.whl')} {sys.version}"
