"""First launch of the installed plug-in: Python libraries, settings, model, then the whole map.

Usage (by the plug-in):
    SIDUS_HOME=~/Library/Application\\ Support/Sidus PYTHONPATH=<install dir>/sidus.whl \\
    <install dir>/runtime/bin/python3 -m sidus.setup --install-dir <install dir>
        --serum2-vst3 PATH --serum1-vst3 PATH --serum1-presets FOLDER --vital-vst3 PATH --vital-presets FOLDER
        [--presets FOLDER] [--reorganise] [--yes]

The plug-in says which synths it found on this Mac, every time: an empty path is a synth that
is not there. Serum 2, Vital or both: one is enough. --presets is the Serum 2 preset folder,
on the first launch or when the user picks another one; otherwise the saved one stays. The
Refresh button runs it too: it checks that the environment matches the installed version,
brings the settings up to date with the synths found, and goes on with the refresh. Without
any synth option (by hand), the saved settings stay as they are.

Standard library only: it runs on the bare Python of the installer. The install dir
(/Library/Application Support/Sidus) holds what the installer brought: that Python
(runtime/), the exact versions of the libraries with their hashes (requirements.lock), the
sidus package (sidus.whl), the default settings (config.default.toml) and the list of the
model's files with their hashes (model.json).

Every step is skipped when it is already done, so a setup that was stopped or failed carries
on where it was. Progress goes to data/plugin/refresh.json like a refresh, "step" being
"python" then "model"; then the setup becomes sidus.refresh (exec), lock and pid included,
which builds or refreshes the map.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import ssl
import subprocess
import sys
import time
import tempfile
import tomllib
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import config
from .progress import Status, lock, now, paths

VENV = "python"  # in the Sidus home
DONE_MARK = "sidus-installed.txt"  # in the venv: what was installed, to skip it next time


class Stopped(Exception):
    pass


def _stop(signum, frame) -> None:
    raise Stopped


def render_config(template: str, values: dict[tuple[str, str], str]) -> str:
    """The default settings with some `key = "value"` lines replaced, section by section."""
    lines, section, left, skipping = [], "", dict(values), False
    for line in template.splitlines():
        if skipping:  # the rest of an array being replaced
            skipping = not line.strip().startswith("]")
            continue
        header = re.match(r"\[([^\]]+)\]", line.strip())
        if header:
            section = header.group(1).strip()
        key = re.match(r"\s*([A-Za-z0-9_]+)\s*=\s*(.*)", line)
        if key and (section, key.group(1)) in left:
            value = left.pop((section, key.group(1)))
            skipping = key.group(2).startswith("[") and "]" not in key.group(2)
            line = f"{key.group(1)} = {json.dumps(value, ensure_ascii=False)}"
        lines.append(line)
    if left:
        raise ValueError(f"not in the default settings: {sorted(left)}")
    text = "\n".join(lines) + "\n"
    parsed = tomllib.loads(text)  # the result must still be valid
    assert all(parsed[s][k] == v for (s, k), v in values.items())
    return text


def protected(folders: list[str], read_only: list[str]) -> list[str]:
    """The folders that renders may never write to, plus each preset folder not already in."""
    inside = lambda f, r: Path(os.path.expanduser(f)).resolve().is_relative_to(Path(os.path.expanduser(r)).resolve())
    return read_only + [f for f in folders if f and not any(inside(f, r) for r in read_only)]


SYNTH_OPTIONS = ("serum2_vst3", "serum1_vst3", "serum1_presets", "vital_vst3", "vital_presets")


class NoSynth(Exception):
    """Neither Serum 2 with its presets nor Vital: nothing to put on a map."""


def settings_text(install: Path, args: argparse.Namespace, saved: str | None = None) -> str:
    """The installer's defaults with this Mac's synths. What the plug-in did not say comes from
    the saved settings: the Serum 2 preset folder the user chose, mostly. A synth that is not
    there gets empty paths; its preset folder is kept, for when it comes back."""
    template = (install / "config.default.toml").read_text(encoding="utf-8")
    before = tomllib.loads(saved) if saved else {}
    given = lambda option, section, key: getattr(args, option) if getattr(args, option, None) is not None else before.get(section, {}).get(key, "")
    serum2, presets = given("serum2_vst3", "serum2", "vst3"), args.presets or before.get("serum2", {}).get("presets", "")
    serum1, serum1_presets = given("serum1_vst3", "serum1", "vst3"), given("serum1_presets", "serum1", "presets")
    vital_vst3, vital_presets = given("vital_vst3", "vital", "vst3"), given("vital_presets", "vital", "presets")
    vital = bool(vital_vst3 and vital_presets)  # Vital needs both
    if not (serum2 and presets) and not vital:
        raise NoSynth("neither Serum 2 nor Vital: nothing to put on a map")
    folders = [presets, serum1_presets] + [vital_presets] * vital
    read_only = protected(folders, tomllib.loads(template)["safety"]["read_only"])
    values = {("serum2", "presets"): presets, ("serum2", "vst3"): serum2,
              ("serum1", "presets"): serum1_presets if serum1 else "", ("serum1", "vst3"): serum1,
              ("vital", "vst3"): vital_vst3 if vital else "", ("vital", "presets"): vital_presets if vital else "",
              ("safety", "read_only"): read_only}
    return render_config(template, values)


def write_config(home: Path, text: str) -> None:
    home.mkdir(parents=True, exist_ok=True)
    partial = home / "config.toml.partial"
    partial.write_text(text, encoding="utf-8")
    os.replace(partial, home / "config.toml")
    config.load.cache_clear()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def what_to_install(mark: str | None, lock: str, wheel: str, version: str) -> str:
    """"nothing", "package" (an update of Sidus with the same libraries: the sidus package
    alone) or "all", from the mark the last install left: `<lock hash> <wheel hash> <sys.version>`."""
    parts = mark.split(" ", 2) if mark else []
    if len(parts) != 3 or (parts[0], parts[2]) != (lock, version):
        return "all"
    return "nothing" if parts[1] == wheel else "package"


def install_python(install: Path, home: Path, status: Status, log) -> None:
    """A virtual environment in the Sidus home, from the installer's Python, with the exact
    libraries of the lock file (pip refuses any file whose hash differs) and the sidus package.
    An update of Sidus whose libraries did not change only replaces the sidus package: the whole
    environment took a minute behind a bare « Préparation… » (2026-12-13, NOTES.md)."""
    venv, lockfile, wheel = home / VENV, install / "requirements.lock", install / "sidus.whl"
    lock_hash, wheel_hash = _sha256(lockfile), _sha256(wheel)
    wanted = f"{lock_hash} {wheel_hash} {sys.version}"
    mark = venv / DONE_MARK
    plan = what_to_install(mark.read_text() if mark.exists() else None, lock_hash, wheel_hash, sys.version)
    if plan != "all" and not ready(venv):
        plan = "all"
    if plan == "nothing":
        log("python: already installed")
        return
    python = str(venv / "bin" / "python")
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-deps"]
    mark.unlink(missing_ok=True)  # written again only once all is in place
    if plan == "package":
        status.update(step="python", done=0, total=0)
        log("python: same libraries, the sidus package only")
        _install_sidus(pip, wheel)
    else:
        count = sum(1 for line in lockfile.read_text().splitlines() if re.match(r"[A-Za-z0-9]", line))
        status.update(step="python", done=0, total=count)
        log(f"python: environment in {venv}, {count} libraries")
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(venv)], check=True, env=_own_env())
        process = subprocess.Popen(pip + ["--require-hashes", "--only-binary", ":all:", "-r", str(lockfile)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=_own_env())
        done = 0
        for line in process.stdout:
            print(line.rstrip(), flush=True)
            if line.startswith("Collecting "):
                done += 1
                status.update(often=True, done=min(done, count))
        if process.wait() != 0:
            raise RuntimeError(f"could not install the Python libraries (pip exit {process.returncode})")
        _install_sidus(pip, wheel)
    if not ready(venv):
        raise RuntimeError("the Python environment is incomplete")
    mark.write_text(wanted)


def _install_sidus(pip: list[str], wheel: Path) -> None:
    # pip only takes a wheel under its full name, which the installer drops to keep one path.
    # Forced: a rebuilt wheel may keep its version number.
    with tempfile.TemporaryDirectory() as folder:
        named = Path(folder) / wheel_name(wheel)
        shutil.copyfile(wheel, named)
        if subprocess.run(pip + ["--force-reinstall", str(named)], env=_own_env()).returncode != 0:
            raise RuntimeError("could not install the sidus package")


def _own_env() -> dict[str, str]:
    """The environment without the installer's copy of sidus: pip would take it for an
    installed package, and skip installing it in the new environment."""
    return {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}


def ready(venv: Path) -> bool:
    """The new environment finds the map chain by itself (no numpy loaded: it stays quick)."""
    check = "import importlib.util, sys; sys.exit(importlib.util.find_spec('sidus.refresh') is None)"
    return subprocess.run([str(venv / "bin" / "python"), "-c", check], env=_own_env(), capture_output=True).returncode == 0


def wheel_name(wheel: Path) -> str:
    """sidus-<version>-<tag>.whl, from the wheel's own metadata."""
    with zipfile.ZipFile(wheel) as archive:
        info = next(n for n in archive.namelist() if re.fullmatch(r"sidus-[^/]+\.dist-info/WHEEL", n))
        tag = re.search(r"^Tag: (\S+)$", archive.read(info).decode(), re.M).group(1)
    return f"{info.split('.dist-info')[0]}-{tag}.whl"


def _context() -> ssl.SSLContext:
    """The installer's Python may not know where macOS keeps its certificates."""
    default = ssl.create_default_context()
    if default.cert_store_stats()["x509_ca"] == 0 and Path("/etc/ssl/cert.pem").exists():
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return default


def fetch(url: str, target: Path, size: int, sha256: str, progress=lambda done: None) -> None:
    """Download `url` to `target`, carrying on from a partial file, then check its hash."""
    partial = target.with_name(target.name + ".partial")
    have = partial.stat().st_size if partial.exists() else 0
    if have > size:
        partial.unlink()
        have = 0
    if have < size:
        request = urllib.request.Request(url, headers={"Range": f"bytes={have}-", "User-Agent": "sidus-setup"} if have else {"User-Agent": "sidus-setup"})
        with urllib.request.urlopen(request, timeout=60, context=_context()) as response:
            if have and response.status != 206:  # the server sends it all again
                have = 0
            with open(partial, "ab" if have else "wb") as out:
                while block := response.read(1 << 20):
                    out.write(block)
                    have += len(block)
                    progress(have)
    if _sha256(partial) != sha256:
        partial.unlink()
        raise RuntimeError(f"{target.name}: damaged download, try again")
    os.replace(partial, target)


def install_model(install: Path, status: Status, log) -> None:
    manifest = json.loads((install / "model.json").read_text())
    folder = config.data_dir() / manifest["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    files = manifest["files"]
    missing = [f for f in files if not (folder / f["name"]).exists() or (folder / f["name"]).stat().st_size != f["size"]]
    if not missing:
        log("model: already there")
        return
    total, before = sum(f["size"] for f in files), sum(f["size"] for f in files if f not in missing)
    status.update(step="model", done=before, total=total)
    log(f"model: {len(missing)} files to download from {manifest['base_url']}")
    for f in missing:
        fetch(manifest["base_url"] + f["name"], folder / f["name"], f["size"], f["sha256"],
              lambda have, start=before: status.update(often=True, done=start + have))
        before += f["size"]
    status.update(done=total)


def main() -> int:
    parser = argparse.ArgumentParser(description="First launch of the installed plug-in.")
    parser.add_argument("--install-dir", type=Path, required=True)
    parser.add_argument("--presets", help="folder of the Serum 2 presets: first launch, or to change it")
    # The synths found by the plug-in; empty: not on this Mac. None: not said, the saved settings stay.
    parser.add_argument("--serum2-vst3")
    parser.add_argument("--serum1-vst3")
    parser.add_argument("--serum1-presets")
    parser.add_argument("--vital-vst3", help="Vital.vst3: its presets join the map")
    parser.add_argument("--vital-presets", help="Vital's data folder, where its presets are")
    parser.add_argument("--background", action="store_true", help="started by the plug-in: own session, low priority")
    parser.add_argument("--reorganise", action="store_true", help="passed on to sidus.refresh")
    parser.add_argument("--yes", action="store_true", help="passed on to sidus.refresh")
    args = parser.parse_args()
    if not os.environ.get("SIDUS_HOME"):
        sys.exit("SIDUS_HOME must say where Sidus keeps its data")
    home, install = config.home(), args.install_dir
    # The lock comes before anything is written. Python takes a few seconds to start, and in
    # that time the plug-in cannot tell that a setup is on its way: three clicks started three
    # first launches on 2026-12-12, two of which broke on the settings file. The settings say
    # where the lock is, the new ones on a first launch.
    saved_file = home / "config.toml"
    saved = saved_file.read_text(encoding="utf-8") if saved_file.exists() else None
    told = args.presets or any(getattr(args, o) is not None for o in SYNTH_OPTIONS)
    if not told and saved is None:
        sys.exit("no settings yet: the first launch needs the synths found (--serum2-vst3, --vital-vst3…)")
    try:
        text = settings_text(install, args, saved) if told else saved
    except NoSynth as exc:
        sys.exit(str(exc))
    held = lock(paths(home / tomllib.loads(text)["paths"]["data"])["lock"])
    if held is None:
        print("a refresh or a setup is already running", file=sys.stderr)
        return 3
    if text != saved:
        write_config(home, text)
    where = paths()
    if args.background:
        try:
            os.setsid()
        except PermissionError:
            pass
        os.nice(10)

    def log(message: str) -> None:
        print(time.strftime("%H:%M:%S"), message, flush=True)

    status = Status(where["status"], state="running", step="", pid=os.getpid(), started=now(), setup=True)
    log(f"setup started, pid {os.getpid()}, home {home}")
    signal.signal(signal.SIGTERM, _stop)
    try:
        install_python(install, home, status, log)
        install_model(install, status, log)
    except (Stopped, KeyboardInterrupt):
        status.update(state="stopped", step="", finished=now())
        log("stopped")
        return 130
    except Exception as exc:  # anything: the plug-in must hear of it
        traceback.print_exc()
        message = f"download failed ({exc.reason})" if isinstance(exc, urllib.error.URLError) else str(exc) or type(exc).__name__
        status.update(state="failed", step="", finished=now(), message=message)
        log("failed")
        return 1
    # Now the map, in the new environment, with the lock handed over. The sidus package
    # comes from that environment from now on, not from the installer's copy.
    os.set_inheritable(held.fileno(), True)
    python = str(home / VENV / "bin" / "python")
    command = [python, "-m", "sidus.refresh", "--lock-fd", str(held.fileno())]
    command += ["--reorganise"] * args.reorganise + ["--yes"] * args.yes
    log("environment ready: " + " ".join(command[1:]))
    os.execve(python, command, _own_env())


if __name__ == "__main__":
    sys.exit(main())
