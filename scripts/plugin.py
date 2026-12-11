"""Build, test and install the Sidus plug-in.

Usage: .venv/bin/python scripts/plugin.py build     compile the VST3 and the unit tests (build/plugin/)
       .venv/bin/python scripts/plugin.py test      run the C++ unit tests
       .venv/bin/python scripts/plugin.py install   copy the VST3 into ~/Library/Audio/Plug-Ins/VST3/

CMake and Ninja come from .venv/, the compiler from Apple's command line tools.
Installing is the only write outside data/ that the user allowed (2026-12-11), and only to
the one bundle below. A plug-in that FL Studio has loaded must not be replaced while FL runs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "plugin"
BUILD = ROOT / "build" / "plugin"
BUNDLE_NAME = "Sidus.vst3"
BUILT = BUILD / "Sidus_artefacts" / "Release" / "VST3" / BUNDLE_NAME
TESTS = BUILD / "SidusTests_artefacts" / "Release" / "SidusTests"
INSTALLED = Path.home() / "Library" / "Audio" / "Plug-Ins" / "VST3" / BUNDLE_NAME


def _env() -> dict:
    env = dict(os.environ)
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env.get('PATH', '')}"
    return env


def _run(*command: str | Path) -> None:
    print("$", " ".join(str(c) for c in command), flush=True)
    subprocess.run([str(c) for c in command], check=True, env=_env())


def build() -> None:
    bin_dir = Path(sys.executable).parent
    if not (BUILD / "build.ninja").exists():
        _run(bin_dir / "cmake", "-S", SOURCE, "-B", BUILD, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_MAKE_PROGRAM={bin_dir / 'ninja'}")
    _run(bin_dir / "cmake", "--build", BUILD, "--target", "Sidus_VST3", "SidusTests")
    # JUCE signs the bundle, then adds Resources/moduleinfo.json, which breaks the seal on a
    # fresh build. Sign again, ad hoc, once the bundle is complete.
    _run("codesign", "--force", "--sign", "-", "--timestamp=none", BUILT)
    check_signature(BUILT)
    print("built:", BUILT)


def check_signature(bundle: Path) -> None:
    result = subprocess.run(["codesign", "--verify", "--strict", bundle], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"invalid signature on {bundle}: {result.stderr.strip()}")


def test() -> None:
    if not TESTS.exists():
        sys.exit("no test program: run `scripts/plugin.py build` first")
    _run(TESTS)


def fl_studio_running() -> bool:
    return subprocess.run(["pgrep", "-x", "OsxFL"], capture_output=True).returncode == 0


def install() -> None:
    if not BUILT.is_dir():
        sys.exit("nothing to install: run `scripts/plugin.py build` first")
    check_signature(BUILT)
    if INSTALLED.exists() and fl_studio_running():
        sys.exit("FL Studio is running: close it first, a loaded plug-in must not be replaced")
    assert INSTALLED.name == BUNDLE_NAME and INSTALLED.parent == Path.home() / "Library/Audio/Plug-Ins/VST3"
    INSTALLED.parent.mkdir(parents=True, exist_ok=True)
    if INSTALLED.exists():
        shutil.rmtree(INSTALLED)
    shutil.copytree(BUILT, INSTALLED, symlinks=True)
    check_signature(INSTALLED)
    print("installed:", INSTALLED)


if __name__ == "__main__":
    command = {"build": build, "test": test, "install": install}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if not command:
        sys.exit(__doc__)
    command()
