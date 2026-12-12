"""Build, test and install the Sidus plug-in.

Usage: .venv/bin/python scripts/plugin.py juce      download JUCE into third_party/, checked by its hash
       .venv/bin/python scripts/plugin.py build     compile the VST3 and the unit tests (build/plugin/)
       .venv/bin/python scripts/plugin.py test      run the C++ unit tests
       .venv/bin/python scripts/plugin.py install   copy the VST3 into ~/Library/Audio/Plug-Ins/VST3/

This is the development edition, "Sidus Dev", which reads the project folder; the edition
for other Macs is built by scripts/package.py. CMake and Ninja come from .venv/, the
compiler from Apple's command line tools.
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


# JUCE, under the AGPLv3 like Sidus (third_party/JUCE/LICENSE.md).
JUCE = {
    "url": "https://github.com/juce-framework/JUCE/releases/download/9.0.7/juce-9.0.7-osx.zip",
    "sha256": "e343b0563cf0e36e81b4663d977e28c3d2253347bf2d0b8f6db03d6a2fa48bbb",
}


def juce() -> None:
    import hashlib
    import urllib.request
    import zipfile

    third_party = ROOT / "third_party"
    if (third_party / "JUCE" / "CMakeLists.txt").exists():
        print("JUCE is already in", third_party / "JUCE")
        return
    archive = third_party / JUCE["url"].rsplit("/", 1)[1]
    third_party.mkdir(exist_ok=True)
    if not archive.exists():
        print("downloading", JUCE["url"], flush=True)
        with urllib.request.urlopen(JUCE["url"], timeout=120) as response, open(archive.with_suffix(".partial"), "wb") as out:
            shutil.copyfileobj(response, out)
        archive.with_suffix(".partial").rename(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != JUCE["sha256"]:
        archive.unlink()
        sys.exit("the JUCE archive does not have the expected hash: deleted, try again")
    # The archive holds apps (Projucer): unzip keeps their links and permissions.
    _run("unzip", "-q", archive, "-d", third_party)
    print("JUCE is in", third_party / "JUCE")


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
        _run(bin_dir / "cmake", "-S", SOURCE, "-B", BUILD, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_MAKE_PROGRAM={bin_dir / 'ninja'}", "-DSIDUS_EDITION=dev")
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


def stamp(bundle: Path) -> None:
    """Date the bundle folder now. FL Studio knows a plug-in by its path and the date of that
    folder: copying kept the date of the first build (2026-12-11), so FL went on showing the
    plug-in as it was then, under another name and identifier (NOTES.md, phase 6)."""
    os.utime(bundle)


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
    stamp(INSTALLED)
    check_signature(INSTALLED)
    print("installed:", INSTALLED)


if __name__ == "__main__":
    command = {"juce": juce, "build": build, "test": test, "install": install}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if not command:
        sys.exit(__doc__)
    command()
