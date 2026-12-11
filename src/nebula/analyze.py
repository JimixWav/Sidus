"""Compare the rendered presets by sound: embeddings, neighbours, 2D map and guessed types.

Usage: .venv/bin/python -m nebula.analyze [--full]
       .venv/bin/python -m nebula.analyze --search "dark growling bass" [--count N]

Only new or modified renders go through the model, and they are saved as they come: run
the same command again after an interruption. The map, the neighbours and the guesses
depend on every preset, so they are computed again each time, in seconds.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile

from . import batch, clap, config, measure
from .adapters.serum2 import Serum2Adapter

# Tables of their own: the index rewrites `presets`, it must not lose any of this.
SCHEMA = """
CREATE TABLE IF NOT EXISTS sounds (
    preset_id INTEGER PRIMARY KEY REFERENCES presets (id),
    source TEXT NOT NULL,         -- render and model behind this row, see source_key
    brightness_hz REAL NOT NULL,  -- these three explain a resemblance,
    attack_s REAL NOT NULL,       -- they play no part in the neighbours
    sustain_s REAL NOT NULL,
    x REAL,                       -- position on the map, 0 to 1
    y REAL
);
CREATE TABLE IF NOT EXISTS neighbours (
    preset_id INTEGER NOT NULL REFERENCES presets (id),
    rank INTEGER NOT NULL,        -- 1 is the closest
    neighbour_id INTEGER NOT NULL REFERENCES presets (id),
    similarity REAL NOT NULL,     -- cosine, in the space of the model
    PRIMARY KEY (preset_id, rank)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS guesses (
    preset_id INTEGER PRIMARY KEY REFERENCES presets (id),
    category TEXT NOT NULL,
    share REAL NOT NULL           -- of the neighbours' votes
);
-- What to read to know the type of a preset: a guess only ever fills a gap.
CREATE VIEW IF NOT EXISTS preset_types AS
    SELECT p.id AS preset_id, COALESCE(p.category, g.category) AS category,
           CASE WHEN p.category IS NULL AND g.category IS NOT NULL THEN 'guessed' ELSE p.category_source END AS category_source
    FROM presets p LEFT JOIN guesses g ON g.preset_id = p.id;
"""

VERSION = 1  # raise it when the descriptors or the way sounds are fed to the model change
CHUNK = 128  # renders between two saves
SEARCH_SENTENCE = "This is a sound of {}."  # finds more than the bare words, figures in NOTES.md


@dataclass(frozen=True)
class Settings:
    model: Path
    revision: str
    neighbours: int
    voters: int
    min_share: float
    guessed_types: tuple[str, ...]  # the others are not guessed reliably enough
    umap: dict

    @classmethod
    def load(cls) -> Settings:
        c = config.load()["analysis"]
        return cls(config.data_dir() / c["model"], c["model_revision"], c["neighbours"], c["guess_voters"], c["guess_min_share"], tuple(c["guess_types"]), config.load()["map"])


@dataclass
class Embeddings:
    """Unit vectors, each next to its preset and source, in a single file that is replaced
    in one step: the numbers can never drift away from the presets they describe."""

    ids: np.ndarray
    sources: np.ndarray
    vectors: np.ndarray

    @classmethod
    def load(cls, path: Path) -> Embeddings:
        if not path.exists():
            return cls(np.empty(0, "i8"), np.empty(0, "U40"), np.empty((0, 0), "f4"))
        table = np.load(path)
        return cls(table["preset_id"], table["source"], table["vector"])

    def save(self, path: Path) -> None:
        table = np.empty(len(self.ids), [("preset_id", "i8"), ("source", "U40"), ("vector", "f4", (self.vectors.shape[1],))])
        table["preset_id"], table["source"], table["vector"] = self.ids, self.sources, self.vectors
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        with open(partial, "wb") as fh:
            np.save(fh, table)
        os.replace(partial, path)

    def updated(self, ids: list[int], sources: list[str], vectors: np.ndarray) -> Embeddings:
        kept = ~np.isin(self.ids, ids)
        if not kept.any():
            return Embeddings(np.array(ids, "i8"), np.array(sources, "U40"), vectors)
        return Embeddings(np.r_[self.ids[kept], ids], np.r_[self.sources[kept], sources], np.vstack([self.vectors[kept], vectors]))

    def only(self, ids) -> Embeddings:
        """Restricted to these presets, in order of id."""
        chosen = np.flatnonzero(np.isin(self.ids, list(ids)))
        chosen = chosen[np.argsort(self.ids[chosen])]
        return Embeddings(self.ids[chosen], self.sources[chosen], self.vectors[chosen])


@dataclass
class Summary:
    embedded: int = 0
    up_to_date: int = 0
    removed: int = 0
    unreadable: int = 0
    guessed: int = 0
    seconds: float = 0.0


def connect(path: Path | None = None) -> sqlite3.Connection:
    db = batch.connect(path)
    db.executescript(SCHEMA)
    return db


def embeddings_path(plugin: str) -> Path:
    return config.data_dir() / "embeddings" / f"{plugin}.npy"


def source_key(rendered_at: str, revision: str) -> str:
    """Changes whenever a preset must go through the model again."""
    return hashlib.sha1(f"{rendered_at} {revision} {VERSION}".encode()).hexdigest()


def similarities(vectors: np.ndarray) -> np.ndarray:
    """Cosine between all pairs, with -inf for a sound and itself."""
    table = vectors @ vectors.T
    np.fill_diagonal(table, -np.inf)
    return table


def closest(table: np.ndarray, count: int) -> np.ndarray:
    """For each row, the columns of its `count` highest values, best first."""
    return np.argsort(-table, axis=1, kind="stable")[:, :count]


def vote(table: np.ndarray, kinds: np.ndarray, voters: int) -> tuple[np.ndarray, np.ndarray]:
    """The type that the closest sounds agree on, and its share of the votes.

    `table` has a column per voter and `kinds` their types. Closer voters weigh more."""
    near = closest(table, voters)
    weights = np.clip(np.take_along_axis(table, near, axis=1), 1e-9, None)
    names = np.unique(kinds)
    scores = np.stack([np.where(kinds[near] == name, weights, 0).sum(axis=1) for name in names], axis=1)
    return names[scores.argmax(axis=1)], scores.max(axis=1) / weights.sum(axis=1)


def project(vectors: np.ndarray, settings: dict) -> np.ndarray:
    """Positions between 0 and 1, with the same scale on both axes. The same sounds and
    settings always give the same map."""
    import umap  # slow to import

    points = umap.UMAP(**settings | {"n_neighbors": min(settings["n_neighbors"], len(vectors) - 1)}).fit_transform(vectors)
    points = points - (points.min(axis=0) + points.max(axis=0)) / 2
    return points / (2 * np.abs(points).max()) + 0.5


def _listen(path: Path) -> tuple[np.ndarray, dict]:
    """What the model hears of a render, and its descriptors."""
    audio, rate = soundfile.read(path, dtype="float32", always_2d=True)
    described = {name: getattr(measure, name)(audio, rate) for name in ("brightness_hz", "attack_s", "sustain_s")}
    return clap.to_clap_rate(audio, rate), described


def embed(db: sqlite3.Connection, plugin: str, model, renders: Path, file: Path, settings: Settings, *, full: bool = False, log=lambda message: None) -> tuple[Embeddings, Summary]:
    """Bring the embeddings and the descriptors in step with the renders.

    `model` is a function that returns the CLAP model: nothing to do, nothing to load."""
    usable = db.execute(
        "SELECT r.preset_id, r.rendered_at FROM renders r JOIN presets p ON p.id = r.preset_id"
        " WHERE p.plugin = ? AND p.status = 'indexed' AND r.status != 'failed' ORDER BY r.preset_id",
        (plugin,),
    )
    wanted = {row["preset_id"]: source_key(row["rendered_at"], settings.revision) for row in usable}
    stored = Embeddings.load(file)
    in_file = dict(zip(stored.ids.tolist(), stored.sources.tolist()))
    in_db = dict(tuple(row) for row in db.execute("SELECT preset_id, source FROM sounds"))
    current = {i for i, source in wanted.items() if in_file.get(i) == in_db.get(i) == source}
    todo = [i for i in wanted if full or i not in current]
    summary = Summary(up_to_date=len(wanted) - len(todo), removed=len(in_file.keys() - wanted.keys()))
    # Dropped first: vectors of two models must never be compared, or even share a file.
    stored = stored.only(current)

    started, unreadable = time.perf_counter(), set()
    with ThreadPoolExecutor() as pool:
        for start in range(0, len(todo), CHUNK):
            jobs = {i: pool.submit(_listen, renders / f"{i}.flac") for i in todo[start : start + CHUNK]}
            heard = {}
            for i, job in jobs.items():
                try:
                    heard[i] = job.result()
                except (OSError, soundfile.SoundFileError) as exc:
                    unreadable.add(i)
                    log(f"left out, run nebula.batch again: {exc}")
            if not heard:
                continue
            vectors = model().audio([audio for audio, _ in heard.values()])
            stored = stored.updated(list(heard), [wanted[i] for i in heard], vectors)
            stored.save(file)
            with db:
                db.executemany(
                    "INSERT INTO sounds (preset_id, source, brightness_hz, attack_s, sustain_s) VALUES (:id, :source, :brightness_hz, :attack_s, :sustain_s)"
                    " ON CONFLICT (preset_id) DO UPDATE SET source = :source, brightness_hz = :brightness_hz, attack_s = :attack_s, sustain_s = :sustain_s",
                    [{"id": i, "source": wanted[i], **described} for i, (_, described) in heard.items()],
                )
            summary.embedded += len(heard)
            done = start + len(jobs)
            log(f"{done}/{len(todo)}  {time.perf_counter() - started:.0f} s")

    stored = stored.only(wanted.keys() - unreadable)
    if set(stored.ids.tolist()) != set(Embeddings.load(file).ids.tolist()):
        stored.save(file)
    if len(stored.ids) >= 20 and (stored.vectors @ stored.vectors[0]).min() > 0.99:
        raise RuntimeError("the model hears no difference between the sounds: wrong or untrained weights")
    summary.unreadable = len(unreadable)
    return stored, summary


def run(db: sqlite3.Connection, plugin: str, model, renders: Path, file: Path, settings: Settings, *, full: bool = False, log=lambda message: None) -> Summary:
    """Everything: embeddings, then neighbours, map and guesses, the latter in one transaction."""
    started = time.perf_counter()
    stored, summary = embed(db, plugin, model, renders, file, settings, full=full, log=log)
    if len(stored.ids) < 4:
        raise RuntimeError(f"a map needs a few sounds, found {len(stored.ids)}: run nebula.batch first")
    ids = stored.ids.tolist()
    table = similarities(stored.vectors)
    near = closest(table, min(settings.neighbours, len(ids) - 1))
    points = project(stored.vectors, settings.umap)
    guesses = guess(db, stored, table, settings)
    plugin_rows = "preset_id IN (SELECT id FROM presets WHERE plugin = ?)"
    with db:
        db.execute(f"DELETE FROM neighbours WHERE {plugin_rows}", (plugin,))
        db.execute(f"DELETE FROM guesses WHERE {plugin_rows}", (plugin,))
        for (i,) in db.execute(f"SELECT preset_id FROM sounds WHERE {plugin_rows}", (plugin,)).fetchall():
            if i not in set(ids):
                db.execute("DELETE FROM sounds WHERE preset_id = ?", (i,))
        db.executemany("UPDATE sounds SET x = ?, y = ? WHERE preset_id = ?", [(float(x), float(y), i) for i, (x, y) in zip(ids, points)])
        db.executemany(
            "INSERT INTO neighbours VALUES (?, ?, ?, ?)",
            [(i, rank, ids[j], float(table[row, j])) for row, i in enumerate(ids) for rank, j in enumerate(near[row], 1)],
        )
        db.executemany("INSERT INTO guesses VALUES (?, ?, ?)", guesses)
    summary.guessed = len(guesses)
    summary.seconds = time.perf_counter() - started
    return summary


def guess(db: sqlite3.Connection, stored: Embeddings, table: np.ndarray, settings: Settings) -> list[tuple[int, str, float]]:
    """(preset, type, share of the votes) for the untyped presets whose neighbours agree enough.

    Only presets typed by the index vote, and not those whose render is doubtful."""
    rows = {row["id"]: row for row in db.execute("SELECT p.id, p.category, r.status FROM presets p JOIN renders r ON r.preset_id = p.id")}
    kinds = np.array([rows[i]["category"] or "" for i in stored.ids.tolist()])
    voters = np.flatnonzero((kinds != "") & np.array([rows[i]["status"] == "ok" for i in stored.ids.tolist()]))
    untyped = np.flatnonzero(kinds == "")
    if not len(voters) or not len(untyped):
        return []
    found, shares = vote(table[np.ix_(untyped, voters)], kinds[voters], settings.voters)
    return [(int(stored.ids[i]), str(kind), float(share)) for i, kind, share in zip(untyped, found, shares) if share >= settings.min_share and kind in settings.guessed_types]


def search(stored: Embeddings, model, description: str, count: int = 20) -> list[tuple[int, float]]:
    """The presets that sound most like the description, with their similarity."""
    scores = stored.vectors @ model.text([SEARCH_SENTENCE.format(description)])[0]
    return [(int(stored.ids[i]), float(scores[i])) for i in np.argsort(-scores, kind="stable")[:count]]


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare the rendered presets by sound.")
    parser.add_argument("--full", action="store_true", help="send every render through the model again")
    parser.add_argument("--search", metavar="TEXT", help="instead, list the presets that sound like this, in English")
    parser.add_argument("--count", type=int, default=20, help="number of search results")
    args = parser.parse_args()
    db, adapter, settings = connect(), Serum2Adapter(), Settings.load()
    loaded = []

    def model() -> clap.Clap:
        if not loaded:
            loaded.append(clap.Clap(settings.model))
        return loaded[0]

    file = embeddings_path(adapter.name)
    if args.search:
        for i, score in search(Embeddings.load(file), model(), args.search, args.count):
            row = db.execute("SELECT p.name, p.pack, t.category FROM presets p JOIN preset_types t ON t.preset_id = p.id WHERE p.id = ?", (i,)).fetchone()
            print(f"{score:.2f}  {row['name']}  ({row['category'] or 'no type'}, {row['pack']})")
        return
    s = run(db, adapter.name, model, batch.renders_dir(adapter), file, settings, full=args.full, log=lambda message: print(message, flush=True))
    print(f"embedded {s.embedded}, already up to date {s.up_to_date}, removed {s.removed}, unreadable {s.unreadable}, types guessed {s.guessed}, {s.seconds:.0f} s")


if __name__ == "__main__":
    main()
