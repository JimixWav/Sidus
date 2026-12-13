"""Export the map for the plug-in: data/plugin/map.json, everything the page shows.

Usage: .venv/bin/python -m sidus.mapdata

Run after sidus.analyze. The plug-in reads this one file when its window opens: it never
queries the database for the map, so the Python side may change its tables freely.
The file is replaced in one step, so the plug-in never reads half of it.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import analyze, config
from .progress import write_json as write
# 2 (2026-12-13): "w" is the render reason in English, which the page says in its own language.
FORMAT = 2  # bumped when the page must change to read the file
SERUM1, SERUM2, VITAL = 1, 2, 3  # the page's codes for the synths: "s" of each point


def synth(plugin: str, path: str) -> int:
    """Which synth plays a preset. The Serum 2 library also holds Serum 1 presets: the
    extension tells them apart."""
    if plugin == "vital":
        return VITAL
    return SERUM1 if path.lower().endswith(".fxp") else SERUM2


def map_path() -> Path:
    return config.data_dir() / "plugin" / "map.json"


def build(db: sqlite3.Connection, plugins: set[str] | None = None) -> dict:
    """Every preset that has a place on the map, with all its stored neighbours (by id, closest first):
    the page shows the first ten that pass its filters. With `plugins`, only the presets of these
    synths: those of a synth that left the Mac leave the map, and the neighbour lists.

    A file can be in two packs at once (71 Vital presets on this Mac): both copies stay on the
    map, but a list of neighbours names each sound once, and never the preset's own copy."""
    rows = db.execute(
        "SELECT p.id, p.plugin, p.sha1, p.name, p.pack, p.author, p.path, p.tags, t.category, t.category_source, r.status, r.reason,"
        " s.brightness_hz, s.attack_s, s.sustain_s, s.x, s.y"
        " FROM sounds s JOIN presets p ON p.id = s.preset_id JOIN renders r ON r.preset_id = p.id"
        " JOIN preset_types t ON t.preset_id = p.id"
        " WHERE s.x IS NOT NULL AND p.status = 'indexed' ORDER BY p.id"
    ).fetchall()
    if plugins is not None:
        rows = [r for r in rows if r["plugin"] in plugins]
    placed = {r["id"] for r in rows}
    near: dict[int, list[int]] = {i: [] for i in placed}
    sound = {r["id"]: r["sha1"] or f"#{r['id']}" for r in rows}  # same file, same sound
    heard: dict[int, set[str]] = {i: {sound[i]} for i in placed}
    for i, neighbour in db.execute("SELECT preset_id, neighbour_id FROM neighbours ORDER BY preset_id, rank"):
        if i in near and neighbour in placed and sound[neighbour] not in heard[i]:
            near[i].append(neighbour)
            heard[i].add(sound[neighbour])
    points = [
        {
            "i": r["id"],
            "n": r["name"],
            "p": r["pack"],
            "au": r["author"],
            "c": r["category"] or "",
            "g": int(r["category_source"] == "guessed"),
            "s": synth(r["plugin"], r["path"]),
            "w": r["reason"] if r["status"] != "ok" else "",
            "t": json.loads(r["tags"]),
            "b": round(r["brightness_hz"]),
            "a": round(r["attack_s"], 3),
            "d": round(r["sustain_s"], 2),
            "x": round(r["x"], 5),
            "y": round(r["y"], 5),
            "nn": near[r["id"]],
        }
        for r in rows
    ]
    return {"format": FORMAT, "generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "points": points}


def main() -> None:
    started = time.perf_counter()
    data = build(analyze.connect())
    write(data, map_path())
    print(f"{len(data['points'])} presets on the map, {map_path().stat().st_size / 1e6:.1f} MB, {time.perf_counter() - started:.1f} s: {map_path()}")


if __name__ == "__main__":
    main()
