"""Keep the `presets` table of data/sidus.db in step with the preset library.

Usage: .venv/bin/python -m sidus.index [--full] [--synth serum2|vital]

Preset files are only ever read. A preset whose modification time has not changed is
skipped, so a second run is nearly free. `--full` reads everything again, which is
needed after a change to the type rules or to what an adapter supports.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .adapters.base import Adapter, NotAPreset, PresetInfo
from .categories import classify

# status: indexed     ready to be rendered
#         unsupported known preset that we cannot render, see status_reason
#         error       unreadable or damaged file, see status_reason
#         missing     the file is gone; the row stays so that its id is never reused
SCHEMA = """
CREATE TABLE IF NOT EXISTS presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    sha1 TEXT NOT NULL,
    mtime INTEGER NOT NULL,  -- nanoseconds
    name TEXT NOT NULL,
    author TEXT NOT NULL,
    pack TEXT NOT NULL,
    folder TEXT NOT NULL,
    tags TEXT NOT NULL,  -- JSON list
    description TEXT NOT NULL,
    category_raw TEXT NOT NULL,
    category TEXT,
    category_source TEXT NOT NULL CHECK (category_source IN ('tag', 'name', 'folder', 'none')),
    status TEXT NOT NULL CHECK (status IN ('indexed', 'unsupported', 'error', 'missing')),
    status_reason TEXT NOT NULL
)
"""


@dataclass
class Summary:
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    missing: int = 0  # newly missing in this run
    ignored: list[tuple[Path, str]] = field(default_factory=list)  # (file, reason)


def db_path() -> Path:
    return config.data_dir() / "sidus.db"


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute(SCHEMA)
    return db


def _sha1(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha1").hexdigest()


def _record(adapter: Adapter, info: PresetInfo) -> dict:
    """The database row for one file. Raises NotAPreset if it must be left out."""
    meta = {"title": "", "author": "", "description": "", "tags": []}
    sha1 = ""
    try:
        sha1 = _sha1(info.path)
        meta |= adapter.metadata(info.path)
    except NotAPreset:
        raise
    except Exception as exc:  # whatever is wrong with one file, the others must go on
        meta |= {"status": "error", "status_reason": f"{type(exc).__name__}: {exc}"}
    category = classify(info.name, info.folder, meta["tags"], meta["title"])
    return {
        "plugin": adapter.name,
        "path": str(info.path),
        "sha1": sha1,
        "mtime": info.mtime_ns,
        "name": info.name,
        "author": meta["author"],
        "pack": info.pack,
        "folder": info.folder,
        "tags": json.dumps(meta["tags"], ensure_ascii=False),
        "description": meta["description"],
        "category_raw": category.raw,
        "category": category.kind,
        "category_source": category.source,
        "status": meta["status"],
        "status_reason": meta["status_reason"],
    }


def update(db: sqlite3.Connection, adapter: Adapter, full: bool = False) -> Summary:
    """Bring the rows of one synth up to date, in a single transaction."""
    found = adapter.scan()
    gone = {r["path"]: r for r in db.execute("SELECT * FROM presets WHERE plugin = ?", (adapter.name,))}

    summary = Summary()
    with db:
        for info in found:
            row = gone.get(str(info.path))
            if row and not full and row["mtime"] == info.mtime_ns and row["status"] != "missing":
                del gone[row["path"]]
                summary.unchanged += 1
                continue
            try:
                record = _record(adapter, info)
            except NotAPreset as exc:
                summary.ignored.append((info.path, str(exc)))
                continue
            columns = list(record)
            if not row:
                db.execute(f"INSERT INTO presets ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})", record)
                summary.new += 1
                continue
            # Not an upsert: SQLite would use up an id each time.
            db.execute(f"UPDATE presets SET {', '.join(f'{c} = :{c}' for c in columns)} WHERE path = :path", record)
            del gone[row["path"]]
            # A file that was only touched, or read again by `full`, is not an update.
            if any(row[c] != record[c] for c in columns if c != "mtime"):
                summary.updated += 1
            else:
                summary.unchanged += 1
        for row in gone.values():
            if row["status"] != "missing":
                db.execute("UPDATE presets SET status = 'missing', status_reason = 'file not found' WHERE id = ?", (row["id"],))
                summary.missing += 1
    return summary


def main() -> None:
    from . import synths

    parser = argparse.ArgumentParser(description="Index the preset libraries of the installed synths.")
    parser.add_argument("--full", action="store_true", help="read every preset again")
    parser.add_argument("--synth", action="append", choices=synths.NAMES, help="only this synth (repeatable)")
    args = parser.parse_args()
    db = connect()
    for adapter in synths.chosen(args.synth):
        s = update(db, adapter, full=args.full)
        print(f"{adapter.name}: new {s.new}, updated {s.updated}, unchanged {s.unchanged}, missing {s.missing}, ignored {len(s.ignored)}")
        for path, reason in s.ignored:
            print(f"  ignored: {path.name}: {reason}")
    for plugin, status, count in db.execute("SELECT plugin, status, count(*) FROM presets GROUP BY plugin, status ORDER BY 1, 3 DESC"):
        print(f"  {plugin} {status}: {count}")


if __name__ == "__main__":
    main()
