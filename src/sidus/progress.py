"""Progress file and lock of the long jobs the plug-in starts: sidus.setup, then sidus.refresh.

Standard library only: sidus.setup runs on the bare Python of the installer, before numpy
and the rest are installed.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path

from . import config


def paths(data: Path | None = None) -> dict[str, Path]:
    """Where the jobs keep their progress, lock and log: under `data`, by default config's."""
    data = data or config.data_dir()
    return {"status": data / "plugin" / "refresh.json", "lock": data / "plugin" / "refresh.lock", "log": data / "logs" / "refresh.log"}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def write_json(data: dict, path: Path) -> None:
    """Replaced in one step: a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(partial, path)


class Status:
    """refresh.json, written again at each change. The plug-in reads it every second."""

    def __init__(self, path: Path, **fields):
        self.path, self.fields, self.written = path, fields, 0.0
        self.write()

    def update(self, *, often: bool = False, **fields) -> None:
        """`often`: from a progress callback, written twice a second at most."""
        self.fields.update(fields)
        if not often or time.monotonic() - self.written >= 0.5:
            self.write()

    def write(self) -> None:
        write_json(self.fields, self.path)
        self.written = time.monotonic()


def lock(path: Path, patience_s: float = 1.0):
    """An open file holding the lock until the process ends, or None if another job holds it.
    The plug-in tests the same lock, for an instant, to know whether a job runs: hence the
    patience. The lock survives `exec`: sidus.setup hands it over to sidus.refresh."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, give_up = open(path, "a"), time.monotonic() + patience_s
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except BlockingIOError:
            if time.monotonic() >= give_up:
                handle.close()
                return None
            time.sleep(0.05)
