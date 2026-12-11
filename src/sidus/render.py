"""Run one preset render in a subprocess that can crash, hang or misbehave safely.

The subprocess has a timeout and runs under macOS `sandbox-exec` with writes denied
on the preset and plugin folders, because Serum keeps its own database inside the
preset folder and could otherwise write to it.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path

from . import config
from .adapters.base import RenderProtocol, RenderResult

SANDBOX = "/usr/bin/sandbox-exec"
_running: set[int] = set()  # process groups of the renders under way, for stop_all()
_running_lock = threading.Lock()


def sandbox_profile(read_only: list[str]) -> str:
    rules = []
    for entry in read_only:
        path = os.path.realpath(os.path.expanduser(entry))
        if '"' in path or "\\" in path:
            raise ValueError(f"unsupported character in read-only path: {path}")
        rules.append(f'(subpath "{path}")')
    return f"(version 1)(allow default)(deny file-write* {' '.join(rules)})"


def run_isolated(args: list[str], timeout_s: float) -> tuple[int | None, str]:
    """Run a command write-locked. Returns (exit code or None on timeout, stderr)."""
    command = [SANDBOX, "-p", sandbox_profile(config.load()["safety"]["read_only"]), *args]
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True
    )
    with _running_lock:
        _running.add(process.pid)
    try:
        _, stderr = process.communicate(timeout=timeout_s)
        return process.returncode, stderr
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return None, ""
    finally:
        with _running_lock:
            _running.discard(process.pid)


def stop_all() -> None:
    """Kill every render under way, synth included: each runs in a process group of its own,
    out of reach of a signal sent to ours."""
    with _running_lock:
        groups = list(_running)
    for group in groups:
        try:
            os.killpg(group, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # finished in the meantime


def render_isolated(
    plugin: str,
    path: Path | None,
    out_path: Path,
    protocol: RenderProtocol,
    timeout_s: float | None = None,
    extra_takes: tuple[Path, ...] = (),
) -> RenderResult:
    """Render to `out_path`. `extra_takes` render the preset again in the same process:
    a fresh Serum always starts from the same random seed, so only these show how much
    the preset varies from one note to the next."""
    timeout_s = timeout_s or config.load()["safety"]["render_timeout_s"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sidus-render-") as tmp:
        job, report = Path(tmp) / "job.json", Path(tmp) / "result.json"
        job.write_text(
            json.dumps(
                {
                    "plugin": plugin,
                    "preset": str(path.resolve()) if path else None,
                    "outs": [str(p.resolve()) for p in (out_path, *extra_takes)],
                    "result": str(report),
                    "protocol": asdict(protocol),
                }
            )
        )
        started = time.perf_counter()
        code, stderr = run_isolated([sys.executable, "-m", "sidus.render_worker", str(job)], timeout_s)
        seconds = time.perf_counter() - started
        if code is None:
            return RenderResult(False, seconds, f"timeout after {timeout_s} s")
        if not report.exists():
            tail = stderr.strip().splitlines()[-1:] or ["no output"]
            return RenderResult(False, seconds, f"worker died (exit {code}): {tail[0]}")
        outcome = json.loads(report.read_text())
    return RenderResult(outcome["ok"], seconds, outcome.get("reason", ""), outcome.get("info", {}) | {"stderr": stderr})
