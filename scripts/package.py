"""Build the Mac installer of Sidus, dist/Sidus-<version>.pkg, and the files it pins.

Usage: .venv/bin/python scripts/package.py lock      pin the Python libraries: packaging/requirements.lock
       .venv/bin/python scripts/package.py model     list the model's files: packaging/model.json
       .venv/bin/python scripts/package.py build     release plug-in (VST3 + AU), then the .pkg
       .venv/bin/python scripts/package.py expand PKG DIR
                                                     unpack what a .pkg would install into DIR, to test
                                                     it without installing anything

`lock` and `model` read the project's .venv and data/models/, which were measured and heard
in phases 2 and 3: the installed version gets exactly the same libraries and model. Both
write files that are committed. `build` downloads the installer's own Python (a standalone
build of CPython, the one uv uses) into third_party/ and checks its hash.

The .pkg installs:
    /Library/Audio/Plug-Ins/VST3/Sidus.vst3
    /Library/Audio/Plug-Ins/Components/Sidus.component
    /Library/Application Support/Sidus/   runtime/ (Python), sidus.whl, requirements.lock,
                                          model.json, config.default.toml, LICENSE, VERSION
The rest (libraries, model, the map) is made by the first launch, in the user's own
~/Library/Application Support/Sidus/ (src/sidus/setup.py).
"""

from __future__ import annotations

import hashlib
import json
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import plugin  # noqa: E402  the build helpers of the development plug-in

PACKAGING = ROOT / "packaging"
LOCK = PACKAGING / "requirements.lock"
MODEL = PACKAGING / "model.json"
DIST = ROOT / "dist"
BUILD = ROOT / "build" / "release"
STAGE = ROOT / "build" / "pkg"
INSTALL_DIR = "/Library/Application Support/Sidus"
IDENTIFIER = "community.sidus"
TARGET = {"python": (3, 12), "machine": "arm64"}

# The installer's Python: CPython built to be moved around, by the python-build-standalone
# project (https://github.com/astral-sh/python-build-standalone), same version as .venv.
RUNTIME = {
    "url": "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/"
           "cpython-3.12.16%2B20261211-aarch64-apple-darwin-install_only_stripped.tar.gz",
    "size": 22738866,
    "sha256": "3bd0bed8be496ce15ab7cd4e6d0426a43d72c238c3e101a618f078b8204ce937",
}
HF_REPO = "laion/larger_clap_music_and_speech"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _get_json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sidus-package"}), timeout=60) as response:
        return json.load(response)


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


# ---------------------------------------------------------------- lock
def closure() -> dict[str, str]:
    """Every library that sidus needs to run, with the version installed in .venv."""
    from importlib.metadata import PackageNotFoundError, distribution

    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    pinned, todo = {}, [Requirement(r) for r in distribution("sidus").requires or []]
    while todo:
        requirement = todo.pop()
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        name = canonicalize_name(requirement.name)
        if name in pinned:
            continue
        try:
            installed = distribution(name)
        except PackageNotFoundError:
            sys.exit(f"{name} is needed but not installed in .venv")
        if not requirement.specifier.contains(installed.version, prereleases=True):
            sys.exit(f"{name} {installed.version} does not match {requirement}")
        pinned[name] = installed.version
        todo += [Requirement(r) for r in installed.requires or []]
    return dict(sorted(pinned.items()))


def _macos(tag_platform: str) -> tuple[int, int]:
    found = re.match(r"macosx_(\d+)_(\d+)_", tag_platform)
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


def lock() -> None:
    """requirements.lock: each library at its .venv version, with the hash of every wheel
    that a Mac with Apple Silicon and Python 3.12 may pick. pip refuses anything else."""
    from packaging import tags
    from packaging.utils import parse_wheel_filename

    supported = set(tags.cpython_tags(TARGET["python"], platforms=list(tags.mac_platforms((27, 0), TARGET["machine"]))))
    supported |= set(tags.compatible_tags(TARGET["python"], platforms=list(tags.mac_platforms((27, 0), TARGET["machine"]))))
    entries, oldest_mac = [], (11, 0)
    for name, wanted in closure().items():
        release = _get_json(f"https://pypi.org/pypi/{name}/{wanted}/json")
        wheels = []
        for f in release["urls"]:
            if f["packagetype"] != "bdist_wheel" or f.get("yanked"):
                continue
            wheel_tags = parse_wheel_filename(f["filename"])[3]
            if wheel_tags & supported:
                needs = min(_macos(t.platform) for t in wheel_tags & supported)
                wheels.append((needs, f["filename"], f["digests"]["sha256"]))
        if not wheels:
            sys.exit(f"{name} {wanted}: no wheel for Python {TARGET['python']} on macOS {TARGET['machine']}")
        oldest_mac = max(oldest_mac, min(w[0] for w in wheels))
        entries.append((name, wanted, wheels))
        print(f"{name}=={wanted}: {len(wheels)} wheel(s), from macOS {'.'.join(map(str, min(w[0] for w in wheels)))}")
    lines = [
        f"# Written by `scripts/package.py lock` on {time.strftime('%Y-%m-%d')} from the project's .venv: do not edit.",
        f"# Python {'.'.join(map(str, TARGET['python']))}, Apple Silicon. Installed by src/sidus/setup.py with --require-hashes.",
        f"# macos_min = {oldest_mac[0]}.{oldest_mac[1]}",
    ]
    for name, wanted, wheels in entries:
        lines.append(f"{name}=={wanted} \\")
        hashes = sorted({w[2] for w in wheels})
        lines += [f"    --hash=sha256:{h}" + (" \\" if i < len(hashes) - 1 else "") for i, h in enumerate(hashes)]
    LOCK.parent.mkdir(exist_ok=True)
    LOCK.write_text("\n".join(lines) + "\n")
    print(f"{LOCK.relative_to(ROOT)}: {len(entries)} libraries, macOS {oldest_mac[0]}.{oldest_mac[1]} or later")


def macos_min() -> str:
    found = re.search(r"^# macos_min = ([\d.]+)$", LOCK.read_text(), re.M)
    return found.group(1)


# ---------------------------------------------------------------- model
def _git_blob_sha1(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def model() -> None:
    """model.json: the model's files at the revision measured in phase 3, with their hashes.
    Each local file is first proved identical to Hugging Face's."""
    settings = tomllib.loads((ROOT / "config.toml").read_text())["analysis"]
    folder = ROOT / "data" / settings["model"]
    info = _get_json(f"https://huggingface.co/api/models/{HF_REPO}/revision/{settings['model_revision']}")
    revision = info["sha"]
    assert revision.startswith(settings["model_revision"])
    tree = {e["path"]: e for e in _get_json(f"https://huggingface.co/api/models/{HF_REPO}/tree/{revision}")}
    files = []
    for path in sorted(p for p in folder.iterdir() if not p.name.startswith(".")):  # .cache: left by the download
        remote = tree.get(path.name)
        if remote is None:
            sys.exit(f"{path.name} is not in {HF_REPO}@{revision}")
        sha256 = _sha256(path)
        same = remote["lfs"]["oid"] == sha256 if "lfs" in remote else remote["oid"] == _git_blob_sha1(path)
        if not same or remote["size"] != path.stat().st_size:
            sys.exit(f"{path.name} differs from {HF_REPO}@{revision}")
        files.append({"name": path.name, "size": path.stat().st_size, "sha256": sha256})
    manifest = {
        "repo": HF_REPO, "revision": revision, "licence": info.get("cardData", {}).get("license", ""),
        "folder": settings["model"], "base_url": f"https://huggingface.co/{HF_REPO}/resolve/{revision}/", "files": files,
    }
    MODEL.parent.mkdir(exist_ok=True)
    MODEL.write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"{MODEL.relative_to(ROOT)}: {len(files)} files, {sum(f['size'] for f in files) / 1e6:.0f} MB, licence {manifest['licence']}")


# ---------------------------------------------------------------- build
def runtime_archive() -> Path:
    archive = ROOT / "third_party" / RUNTIME["url"].rsplit("/", 1)[1].replace("%2B", "+")
    if not archive.exists() or _sha256(archive) != RUNTIME["sha256"]:
        archive.parent.mkdir(exist_ok=True)
        print("downloading", RUNTIME["url"], flush=True)
        partial = archive.with_name(archive.name + ".partial")
        with urllib.request.urlopen(RUNTIME["url"], timeout=120) as response, open(partial, "wb") as out:
            shutil.copyfileobj(response, out)
        if partial.stat().st_size != RUNTIME["size"] or _sha256(partial) != RUNTIME["sha256"]:
            partial.unlink()
            sys.exit("the Python archive does not have the expected hash")
        partial.rename(archive)
    return archive


def build_plugin() -> tuple[Path, Path]:
    """The release edition: no path compiled in, data in each user's Application Support."""
    bin_dir = Path(sys.executable).parent
    if not (BUILD / "build.ninja").exists():
        plugin._run(bin_dir / "cmake", "-S", plugin.SOURCE, "-B", BUILD, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                    f"-DCMAKE_MAKE_PROGRAM={bin_dir / 'ninja'}", "-DSIDUS_EDITION=release")
    plugin._run(bin_dir / "cmake", "--build", BUILD, "--target", "Sidus_VST3", "Sidus_AU", "SidusTests")
    plugin._run(BUILD / "SidusTests_artefacts" / "Release" / "SidusTests")  # the unit tests, as this edition sees them
    built = BUILD / "Sidus_artefacts" / "Release"
    bundles = built / "VST3" / "Sidus.vst3", built / "AU" / "Sidus.component"
    for bundle in bundles:
        plugin._run("codesign", "--force", "--sign", "-", "--timestamp=none", bundle)
        plugin.check_signature(bundle)
    return bundles


def build_wheel(into: Path) -> Path:
    plugin._run(sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--quiet", "-w", into, ROOT)
    wheels = list(into.glob("sidus-*.whl"))
    assert len(wheels) == 1, wheels
    return wheels[0].rename(into / "sidus.whl")


def stage() -> Path:
    """The files of the .pkg, laid out as they will be installed, under build/pkg/root."""
    shutil.rmtree(STAGE, ignore_errors=True)
    root = STAGE / "root"
    support = root / INSTALL_DIR.lstrip("/")
    support.mkdir(parents=True)
    vst3, au = build_plugin()
    for bundle, folder in ((vst3, "VST3"), (au, "Components")):
        target = root / "Library/Audio/Plug-Ins" / folder / bundle.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(bundle, target, symlinks=True)
        plugin.stamp(target)  # a new date, or FL Studio keeps what it knew of the last version
    with tarfile.open(runtime_archive()) as archive:
        archive.extractall(STAGE, filter="tar")
    (STAGE / "python").rename(support / "runtime")
    build_wheel(support)
    model_folder = json.loads(MODEL.read_text())["folder"]
    assert model_folder == tomllib.loads((ROOT / "config.toml").read_text())["analysis"]["model"]
    for source, name in ((LOCK, "requirements.lock"), (MODEL, "model.json"), (ROOT / "config.toml", "config.default.toml"), (ROOT / "LICENSE", "LICENSE")):
        shutil.copy2(source, support / name)
    (support / "VERSION").write_text(version() + "\n")
    return root


def _component_plist(root: Path) -> Path:
    """Installed where they belong, even if a copy of the bundle exists elsewhere."""
    plist = STAGE / "components.plist"
    subprocess.run(["pkgbuild", "--analyze", "--root", root, plist], check=True, capture_output=True)
    components = plistlib.loads(plist.read_bytes())
    for c in components:
        c["BundleIsRelocatable"] = False
        c["BundleIsVersionChecked"] = False
    plist.write_bytes(plistlib.dumps(components))
    return plist


def distribution_xml(pkg_name: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
    <title>Sidus {version()}</title>
    <welcome file="welcome.html" mime-type="text/html"/>
    <license file="LICENSE.txt" mime-type="text/plain"/>
    <options customize="never" require-scripts="false" hostArchitectures="arm64"/>
    <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
    <os-version min="{macos_min()}"/>
    <choices-outline><line choice="sidus"/></choices-outline>
    <choice id="sidus" title="Sidus" visible="false"><pkg-ref id="{IDENTIFIER}.pkg"/></choice>
    <pkg-ref id="{IDENTIFIER}.pkg" version="{version()}" onConclusion="none">{pkg_name}</pkg-ref>
</installer-gui-script>
"""


def build() -> None:
    for needed in (LOCK, MODEL, ROOT / "LICENSE"):
        if not needed.exists():
            sys.exit(f"missing {needed.relative_to(ROOT)}")
    root = stage()
    component = STAGE / "sidus-component.pkg"
    plugin._run("pkgbuild", "--root", root, "--component-plist", _component_plist(root), "--identifier", f"{IDENTIFIER}.pkg",
                "--version", version(), "--install-location", "/", "--ownership", "recommended", component)
    resources = STAGE / "resources"
    resources.mkdir()
    shutil.copy2(PACKAGING / "welcome.html", resources / "welcome.html")
    shutil.copy2(ROOT / "LICENSE", resources / "LICENSE.txt")
    distribution = STAGE / "distribution.xml"
    distribution.write_text(distribution_xml(component.name))
    DIST.mkdir(exist_ok=True)
    product = DIST / f"Sidus-{version()}.pkg"
    plugin._run("productbuild", "--distribution", distribution, "--resources", resources, "--package-path", STAGE, product)
    shutil.copy2(PACKAGING / "LISEZMOI.md", DIST / "LISEZMOI.md")
    print(f"{product.relative_to(ROOT)}: {product.stat().st_size / 1e6:.0f} MB, macOS {macos_min()} or later")


def expand(pkg: Path, into: Path) -> None:
    """What the .pkg would install, under `into` instead of /."""
    with tempfile.TemporaryDirectory() as work:
        unpacked = Path(work) / "unpacked"
        subprocess.run(["pkgutil", "--expand-full", pkg, unpacked], check=True)
        payloads = list(unpacked.glob("*.pkg/Payload"))
        assert len(payloads) == 1, payloads
        shutil.copytree(payloads[0], into, symlinks=True, dirs_exist_ok=True)
    print("expanded into", into)


def main() -> None:
    commands = {"lock": lock, "model": model, "build": build}
    if len(sys.argv) == 4 and sys.argv[1] == "expand":
        expand(Path(sys.argv[2]), Path(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
