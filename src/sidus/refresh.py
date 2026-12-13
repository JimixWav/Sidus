"""Bring the map up to date with the preset library: index, render, analyse, export.

Usage: .venv/bin/python -m sidus.refresh [--reorganise] [--yes]

Every installed synth goes on the same map (sidus.synths): Serum 2, with the Serum 1 presets
of its library, and Vital.

The plug-in's « Rafraîchir » button starts it in the background (`--background`); it runs
just as well by hand. One refresh at a time: a second one leaves at once, without touching
anything. Progress goes to data/plugin/refresh.json, which the plug-in reads. Stopped or
interrupted, the next refresh carries on where this one was, like sidus.batch and sidus.analyze.

The placed points stay where they are and new presets settle among their closest sounds;
`--reorganise` computes the whole map again, starting from the current positions. When the
renders would take longer than [refresh] confirm_above_s, it stops before them, in state
"confirm", unless `--yes`.

refresh.json, "state":
  running  "step" is index, render, analyze or map; "done" of "total" while rendering
  confirm  waits for --yes: "to_render" presets, about "estimate_s" seconds
  done     "added": the presets new on the map
  stopped  by the plug-in's Stop button (SIGTERM) or Ctrl+C
  failed   "message" says why, data/logs/refresh.log has the rest
"""

from __future__ import annotations

import argparse
import os
import signal
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from . import analyze, batch, clap, config, index, mapdata, render, synths
from .progress import Status, lock, now, paths
from .adapters.base import Adapter

MODEL_LOAD_S = 20  # loading CLAP, when there is something to hear
EMBED_S = 0.05     # per new render, on the GPU (NOTES.md, phase 3)


def estimate_s(db: sqlite3.Connection, todo: dict[str, int], workers: int) -> float:
    """Rough time to render and hear `todo` (presets per synth), from the past renders. It errs
    on the long side: those were timed with 8 renders at once, which slows each one down."""
    count = sum(todo.values())
    if not count:
        return 0.0
    rendering = 0.0
    for plugin, number in todo.items():
        each = db.execute(
            "SELECT avg(r.seconds) FROM renders r JOIN presets p ON p.id = r.preset_id WHERE p.plugin = ? AND r.status != 'failed'", (plugin,)
        ).fetchone()[0]
        rendering += number * (each or 1.5)
    return rendering / workers + MODEL_LOAD_S + count * EMBED_S


def refresh(
    db: sqlite3.Connection,
    adapters: list[Adapter],
    model,
    status: Status,
    *,
    renders: Path,
    embeddings: Path,
    map_file: Path,
    render_settings: batch.Settings,
    analysis_settings: analyze.Settings,
    workers: int,
    confirm_above_s: float,
    reorganise: bool = False,
    confirmed: bool = False,
    log=lambda message: None,
) -> str:
    """Every step, in order, for every synth. `renders` and `embeddings` hold a folder, or a
    file, per synth. Returns the final state: done or confirm."""
    status.update(state="running", step="index")
    found = {"new": 0, "updated": 0, "missing": 0}
    for adapter in adapters:
        summary = index.update(db, adapter)
        for key in found:
            found[key] += getattr(summary, key)
        log(f"index {adapter.name}: {summary.new} new, {summary.updated} updated, {summary.missing} missing, {summary.unchanged} unchanged")
    status.update(found=found)

    todo = {a.name: len(batch.pending(db, a.name, render_settings, renders / a.name)) for a in adapters}
    total, estimate = sum(todo.values()), estimate_s(db, todo, workers)
    status.update(to_render=total, estimate_s=round(estimate))
    if estimate > confirm_above_s and not confirmed:
        log(f"{total} presets to render, about {estimate / 60:.0f} min: waiting for --yes")
        status.update(state="confirm", step="")
        return "confirm"
    if total:
        status.update(step="render", done=0, total=total)
        done, rendered = 0, batch.Summary()
        for adapter in adapters:
            if not todo[adapter.name]:
                continue
            part = batch.run(
                db, adapter, render_settings, renders / adapter.name, workers, log=log,
                progress=lambda count, _, before=done: status.update(often=True, done=before + count, total=total),
            )
            done += todo[adapter.name]
            for key in ("ok", "flagged", "failed"):
                setattr(rendered, key, getattr(rendered, key) + getattr(part, key))
            log(f"render {adapter.name}: ok {part.ok}, flagged {part.flagged}, failed {part.failed}, {part.seconds:.0f} s")
        status.update(done=total, rendered={"ok": rendered.ok, "flagged": rendered.flagged, "failed": rendered.failed})

    placed_before = {i for (i,) in db.execute("SELECT preset_id FROM sounds WHERE x IS NOT NULL")}
    status.update(step="analyze", done=0, total=0)
    analysed = analyze.run(
        db, analyze.libraries(adapters, renders, embeddings), model, analysis_settings, how="reorganise" if reorganise else "keep",
        log=log, progress=lambda done, total: status.update(often=True, done=done, total=total),
    )
    log(f"analysis: {analysed.embedded} heard, {len(analysed.placed)} placed, {analysed.removed} removed, {analysed.seconds:.0f} s")

    status.update(step="map")
    data = mapdata.build(db, {a.name for a in adapters})
    mapdata.write(data, map_file)
    on_map = {p["i"] for p in data["points"]}
    status.update(state="done", step="", finished=now(), added=sorted(on_map - placed_before), on_map=len(on_map))
    log(f"map: {len(on_map)} presets, {len(on_map - placed_before)} new")
    return "done"


class Stopped(Exception):
    pass


def _stop(signum, frame) -> None:
    render.stop_all()
    raise Stopped


def main() -> int:
    parser = argparse.ArgumentParser(description="Bring the map up to date with the preset library.")
    parser.add_argument("--reorganise", action="store_true", help="compute the whole map again, from the current positions")
    parser.add_argument("--yes", action="store_true", help="render even if it takes long")
    parser.add_argument("--background", action="store_true", help="started by the plug-in: own session, low priority")
    parser.add_argument("--lock-fd", type=int, help="the lock, already held: handed over by sidus.setup")
    args = parser.parse_args()
    where = paths()
    held = os.fdopen(args.lock_fd, "a") if args.lock_fd is not None else lock(where["lock"])
    if held is None:
        print("another refresh is running", file=sys.stderr)
        return 3
    if args.background:
        try:
            os.setsid()  # FL Studio may quit: the refresh goes on
        except PermissionError:
            pass  # already leading its own group
        os.nice(10)  # FL Studio's audio comes first

    def log(message: str) -> None:
        print(time.strftime("%H:%M:%S"), message, flush=True)

    status = Status(where["status"], state="running", step="", pid=os.getpid(), started=now(), reorganise=args.reorganise)
    log(f"refresh started, pid {os.getpid()}, {' '.join(sys.argv[1:]) or 'no options'}")
    signal.signal(signal.SIGTERM, _stop)
    settings, loaded = analyze.Settings.load(), []

    def model() -> clap.Clap:
        if not loaded:
            log("loading the model")
            loaded.append(clap.Clap(settings.model))
        return loaded[0]

    options = config.load()["refresh"]
    try:
        state = refresh(
            analyze.connect(), synths.installed(), model, status,
            renders=config.data_dir() / "renders", embeddings=config.data_dir() / "embeddings", map_file=mapdata.map_path(),
            render_settings=batch.Settings.load(), analysis_settings=settings,
            workers=options["workers"], confirm_above_s=options["confirm_above_s"],
            reorganise=args.reorganise, confirmed=args.yes, log=log,
        )
    except (Stopped, KeyboardInterrupt):
        render.stop_all()
        status.update(state="stopped", step="", finished=now())
        log("stopped")
        return 130
    except Exception as exc:  # anything: the plug-in must hear of it
        traceback.print_exc()
        status.update(state="failed", step="", finished=now(), message=f"{type(exc).__name__}: {exc}")
        log("failed")
        return 1
    return 0 if state == "done" else 2


if __name__ == "__main__":
    sys.exit(main())
