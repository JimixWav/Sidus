"""Render every indexed preset to data/renders/<plugin>/<id>.flac, checked and levelled.

Usage: .venv/bin/python -m sidus.batch [--synth serum2|vital] [--limit N] [--workers N] [--retry-failed] [--verify N]

Each preset gets its own subprocess, so a crash or a hang costs one preset, and every
render starts from the same random state. Results are saved one by one: run the same
command again to carry on after an interruption, or to render new and modified presets.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile

from . import config, index, measure
from .adapters.base import Adapter, RenderProtocol

# A table of its own: the index rewrites `presets`, it must not lose render results.
# status: ok       rendered, every check passed
#         flagged  rendered and kept, but something may be wrong, see reason
#         failed   no usable audio, see reason
SCHEMA = """
CREATE TABLE IF NOT EXISTS renders (
    preset_id INTEGER PRIMARY KEY REFERENCES presets (id),
    sha1 TEXT NOT NULL,      -- preset file and settings behind this render:
    settings TEXT NOT NULL,  -- it is out of date as soon as either one changes
    status TEXT NOT NULL CHECK (status IN ('ok', 'flagged', 'failed')),
    reason TEXT NOT NULL,
    seconds REAL NOT NULL,
    peak_dbfs REAL,      -- the levels are those of the synth, before gain_db
    lufs REAL,
    tail_dbfs REAL,      -- last 100 ms: high when the release was cut short
    gain_db REAL,
    init_distance REAL,  -- spectral distance to the init sound, dB
    read_back TEXT,      -- JSON: what the synth reported after loading
    rendered_at TEXT NOT NULL
)"""

INIT_DISTANCE_DB = 1.0  # closer than this to the init sound is suspicious
RUNAWAY_PEAK_DBFS = 18.0  # peaks above 0 dBFS are normal, these are not


@dataclass(frozen=True)
class Settings:
    protocol: RenderProtocol
    target_lufs: float = -18.0
    ceiling_dbfs: float = -1.0

    @classmethod
    def load(cls) -> Settings:
        batch = config.load()["batch"]
        return cls(RenderProtocol(**config.load()["protocol"]), batch["target_lufs"], batch["ceiling_dbfs"])

    @property
    def key(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)


@dataclass
class Summary:
    ok: int = 0
    flagged: int = 0
    failed: int = 0
    up_to_date: int = 0
    seconds: float = 0.0


@dataclass
class Rendered:
    row: dict
    audio: np.ndarray | None = field(default=None, repr=False)  # levelled, None if failed


def connect(path: Path | None = None) -> sqlite3.Connection:
    db = index.connect(path)
    db.execute(SCHEMA)
    return db


def renders_dir(adapter: Adapter) -> Path:
    return config.data_dir() / "renders" / adapter.name


def problems(audio: np.ndarray, rate: int) -> str:
    """Why this audio cannot be used, or "" if it can."""
    if not np.isfinite(audio).all():
        return "invalid audio: NaN or infinite samples"
    if measure.loudest_dbfs(audio, rate) < measure.SILENCE_DBFS:
        return "silent"
    return ""


def doubts(peak_dbfs: float, init_distance: float, read_back: dict) -> str:
    """Why a usable render may still be wrong, or "" if nothing stands out."""
    found = []
    if read_back.get("lost_files"):
        found.append(f"missing file: {', '.join(read_back['lost_files'])}")
    if read_back.get("mismatches"):
        found.append(f"parameters differ after loading: {', '.join(read_back['mismatches'])}")
    if init_distance < INIT_DISTANCE_DB:
        found.append(f"sounds like the init preset ({init_distance:.1f} dB apart)")
    if peak_dbfs > RUNAWAY_PEAK_DBFS:
        found.append(f"runaway level ({peak_dbfs:+.0f} dBFS peak)")
    return "; ".join(found)


def render_preset(adapter: Adapter, preset: sqlite3.Row, settings: Settings, init: np.ndarray) -> Rendered:
    """Render, check and level one preset. Writes neither to the database nor to `renders`."""
    rate = settings.protocol.sample_rate
    with tempfile.TemporaryDirectory(prefix="sidus-batch-") as tmp:
        wav = Path(tmp) / "raw.wav"
        result = adapter.render(Path(preset["path"]), wav, settings.protocol)
        audio = soundfile.read(wav, dtype="float32", always_2d=True)[0] if result.ok else None
    row = {
        "preset_id": preset["id"],
        "sha1": preset["sha1"],
        "settings": settings.key,
        "status": "failed",
        "reason": result.reason,
        "seconds": result.seconds,
        **dict.fromkeys(("peak_dbfs", "lufs", "tail_dbfs", "gain_db", "init_distance", "read_back")),
        "rendered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if audio is None:
        return Rendered(row)
    read_back = result.info.get("read_back") or {}
    row["read_back"] = json.dumps(read_back, ensure_ascii=False)
    if reason := problems(audio, rate):
        return Rendered(row | {"reason": reason})
    peak, lufs = measure.peak_dbfs(audio), measure.loudness_lufs(audio, rate)
    gain = min(settings.target_lufs - lufs, settings.ceiling_dbfs - peak)
    distance = measure.spectral_distance(audio, init, rate)
    doubt = doubts(peak, distance, read_back)
    row |= {
        "status": "flagged" if doubt else "ok",
        "reason": doubt,
        "peak_dbfs": peak,
        "lufs": lufs,
        "tail_dbfs": measure.rms_dbfs(audio[-rate // 10 :]),
        "gain_db": gain,
        "init_distance": distance,
    }
    return Rendered(row, audio * np.float32(10 ** (gain / 20)))


def _write(path: Path, rendered: Rendered, rate: int) -> None:
    """Put the file in place in one step, so that an interruption never leaves half of it."""
    if rendered.audio is None:
        path.unlink(missing_ok=True)
        return
    partial = path.with_suffix(".partial")
    soundfile.write(partial, rendered.audio, rate, format="FLAC", subtype="PCM_24")
    os.replace(partial, path)


def _save(db: sqlite3.Connection, row: dict) -> None:
    with db:
        db.execute(f"INSERT OR REPLACE INTO renders ({', '.join(row)}) VALUES ({', '.join(':' + c for c in row)})", row)


def _init_sound(adapter: Adapter, settings: Settings) -> np.ndarray:
    """What the synth plays when no preset is loaded. Also proves that rendering works at all."""
    with tempfile.TemporaryDirectory(prefix="sidus-batch-") as tmp:
        wav = Path(tmp) / "init.wav"
        result = adapter.render(None, wav, settings.protocol)
        if not result.ok:
            raise RuntimeError(f"the synth cannot even render its init sound, nothing was changed: {result.reason}")
        return soundfile.read(wav, dtype="float32", always_2d=True)[0]


def pending(db: sqlite3.Connection, plugin: str, settings: Settings, out_dir: Path, retry_failed: bool = False) -> list[sqlite3.Row]:
    """Indexed presets without an up-to-date render.

    Ordered by sha1: always the same order, but packs, formats and heavy presets are
    mixed, which keeps memory in check and makes the first results representative."""
    rows = db.execute(
        "SELECT p.id, p.path, p.sha1, r.status AS render_status, r.sha1 = p.sha1 AND r.settings = ? AS current"
        " FROM presets p LEFT JOIN renders r ON r.preset_id = p.id"
        " WHERE p.plugin = ? AND p.status = 'indexed' ORDER BY p.sha1, p.id",
        (settings.key, plugin),
    )

    def done(row: sqlite3.Row) -> bool:
        if row["render_status"] == "failed":
            return bool(row["current"]) and not retry_failed
        return bool(row["current"]) and (out_dir / f"{row['id']}.flac").exists()

    return [row for row in rows if not done(row)]


def run(
    db: sqlite3.Connection,
    adapter: Adapter,
    settings: Settings,
    out_dir: Path,
    workers: int,
    *,
    limit: int | None = None,
    only: set[int] | None = None,
    retry_failed: bool = False,
    log=lambda message: None,
    progress=lambda done, total: None,
) -> Summary:
    """Render what is missing or out of date."""
    started = time.perf_counter()
    todo = pending(db, adapter.name, settings, out_dir, retry_failed)
    if only is not None:
        todo = [row for row in todo if row["id"] in only]
    indexed = db.execute("SELECT count(*) FROM presets WHERE plugin = ? AND status = 'indexed'", (adapter.name,)).fetchone()[0]
    summary = Summary(up_to_date=(indexed if only is None else len(only)) - len(todo))
    todo = todo[:limit]
    if not todo:
        return summary
    out_dir.mkdir(parents=True, exist_ok=True)
    init = _init_sound(adapter, settings)

    def job(preset: sqlite3.Row) -> Rendered:
        rendered = render_preset(adapter, preset, settings, init)
        if rendered.audio is not None:
            _write(out_dir / f"{preset['id']}.flac", rendered, settings.protocol.sample_rate)
            rendered.audio = None
        return rendered

    def record(rendered: Rendered) -> None:
        _save(db, rendered.row)
        setattr(summary, rendered.row["status"], getattr(summary, rendered.row["status"]) + 1)

    again = []
    with ThreadPoolExecutor(workers) as pool:
        try:
            futures = {pool.submit(job, preset): preset for preset in todo}
            for count, future in enumerate(as_completed(futures), 1):
                rendered = future.result()
                if rendered.row["status"] == "failed":
                    again.append(futures[future])
                else:
                    record(rendered)
                progress(count, len(todo))
                if count % 50 == 0 or count == len(todo):
                    elapsed = time.perf_counter() - started
                    log(f"{count}/{len(todo)}  {elapsed:.0f} s, about {elapsed / count * (len(todo) - count):.0f} s left, {len(again)} to try again")
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise

    # A failure may only be due to the load: it counts once the preset also fails alone.
    for preset in again:
        rendered = render_preset(adapter, preset, settings, init)
        _write(out_dir / f"{preset['id']}.flac", rendered, settings.protocol.sample_rate)
        record(rendered)
        log(f"tried again alone, {rendered.row['status']}: {Path(preset['path']).name} {rendered.row['reason']}")
    summary.seconds = time.perf_counter() - started
    return summary


def verify(
    db: sqlite3.Connection,
    adapter: Adapter,
    settings: Settings,
    out_dir: Path,
    *,
    count: int | None = None,
    only: set[int] | None = None,
    log=lambda message: None,
) -> tuple[int, list[dict]]:
    """Render presets again one at a time and compare them with the stored files.

    Serum 2 can report a preset as loaded while it is still loading, and nothing but the
    sound tells. That only happens under load, so the render made alone is the reference
    and replaces the stored one. Returns the number checked and the differences found.
    Serum 1 also differs now and then, within the normal variation of the preset."""
    stored = db.execute(
        "SELECT p.id, p.path, p.name, p.sha1, r.lufs FROM presets p JOIN renders r ON r.preset_id = p.id AND r.sha1 = p.sha1"
        " WHERE p.plugin = ? AND p.status = 'indexed' AND r.settings = ? AND r.status != 'failed' ORDER BY p.id",
        (adapter.name, settings.key),
    ).fetchall()
    chosen = [row for row in stored if only is None or row["id"] in only]
    if count is not None:
        chosen = random.Random(0).sample(chosen, min(count, len(chosen)))
    rate = settings.protocol.sample_rate
    init = _init_sound(adapter, settings)
    differences = []
    for number, preset in enumerate(chosen, 1):
        path = out_dir / f"{preset['id']}.flac"
        before = soundfile.read(path, dtype="int32", always_2d=True)[0]
        alone = render_preset(adapter, preset, settings, init)
        candidate = path.with_suffix(".check")
        _write(candidate, alone, rate)
        after = soundfile.read(candidate, dtype="int32", always_2d=True)[0] if candidate.exists() else None
        if after is not None and np.array_equal(before, after):
            candidate.unlink()
        else:
            os.replace(candidate, path) if after is not None else path.unlink()
            _save(db, alone.row)
            scale = 2.0**-31
            differences.append(
                {
                    "id": preset["id"],
                    "name": preset["name"],
                    "path": preset["path"],
                    "lufs_change": None if after is None else alone.row["lufs"] - preset["lufs"],
                    "spectral_distance": None if after is None else measure.spectral_distance(before * scale, after * scale, rate),
                }
            )
            log(f"differs: {differences[-1]}")
        if number % 50 == 0:
            log(f"verified {number}/{len(chosen)}, {len(differences)} differ")
    return len(chosen), differences


def main() -> None:
    from . import synths

    parser = argparse.ArgumentParser(description="Render the indexed presets of the installed synths.")
    parser.add_argument("--synth", action="append", choices=synths.NAMES, help="only this synth (repeatable)")
    parser.add_argument("--limit", type=int, help="stop after this many presets, per synth")
    parser.add_argument("--workers", type=int, default=config.load()["batch"]["workers"])
    parser.add_argument("--retry-failed", action="store_true", help="also render the presets that failed before")
    parser.add_argument("--verify", type=int, metavar="N", help="instead, render N stored presets again, one at a time, and compare")
    args = parser.parse_args()
    db, settings = connect(), Settings.load()

    def log(message: str) -> None:
        print(message, flush=True)

    for adapter in synths.chosen(args.synth):
        if args.verify:
            checked, differences = verify(db, adapter, settings, renders_dir(adapter), count=args.verify, log=log)
            print(f"{adapter.name}: {checked} verified, {len(differences)} differed and were replaced")
            continue
        s = run(db, adapter, settings, renders_dir(adapter), args.workers, limit=args.limit, retry_failed=args.retry_failed, log=log)
        print(f"{adapter.name}: ok {s.ok}, flagged {s.flagged}, failed {s.failed}, already up to date {s.up_to_date}, {s.seconds:.0f} s")
        for row in db.execute(
            "SELECT p.name, r.status, r.reason FROM renders r JOIN presets p ON p.id = r.preset_id WHERE p.plugin = ? AND r.status != 'ok' ORDER BY r.status, p.name",
            (adapter.name,),
        ):
            print(f"  {row['status']}: {row['name']}: {row['reason']}")


if __name__ == "__main__":
    main()
