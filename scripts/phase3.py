"""Phase 3: measure the type guesses, then build the map page. Run nebula.analyze first.

Usage: .venv/bin/python scripts/phase3.py types   how often each way of guessing a type is right
       .venv/bin/python scripts/phase3.py map     data/reports/map.html
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from phase2 import french

from nebula import analyze, clap, config
from nebula.adapters.serum2 import Serum2Adapter

PLUGIN = Serum2Adapter.name
REPORTS = config.data_dir() / "reports"
SHOWN = 5  # neighbours listed for each preset
QUIZ_SEED = 20261211  # set before looking at the presets it draws
TYPE_SENTENCES = {
    "bass": ["a deep synth bass sound", "a growling dubstep bass", "a sub bass note"],
    "lead": ["a bright synth lead melody sound", "a loud saw lead synth"],
    "pad": ["a soft sustained ambient synth pad", "slow evolving atmospheric strings"],
    "pluck": ["a short plucked synth sound", "a plucked string"],
    "keys": ["an electric piano or keyboard sound", "an organ or a bell"],
    "fx": ["a sound effect, riser or noise sweep", "a whoosh sound effect"],
    "perc": ["a drum hit, percussion one shot", "a snare, kick or hi-hat"],
    "seq": ["a rhythmic arpeggio synth sequence", "a looping synth pattern"],
    "chord": ["a synth chord stab", "a musical chord played on a synthesizer"],
}
# Button label -> what the model is asked. A fixed list, good and bad results alike.
SEARCHES = {
    "sub": "deep sub bass",
    "basse growl": "growling dubstep bass",
    "basse reese": "reese bass",
    "basse acid": "acid bassline",
    "nappe douce": "soft ambient pad",
    "drone sombre": "dark drone",
    "cordes": "orchestral strings",
    "chœur": "human choir",
    "cuivres": "brass",
    "guitare": "guitar",
    "piano électrique": "electric piano",
    "orgue": "church organ",
    "cloches": "bells",
    "kick": "kick drum",
    "caisse claire": "snare drum",
    "montée": "noise riser",
    "laser": "laser",
    "arpège": "arpeggio",
    "jeu 8 bits": "8-bit video game",
}


def types() -> None:
    db, settings = analyze.connect(), analyze.Settings.load()
    stored = analyze.Embeddings.load(analyze.embeddings_path(PLUGIN))
    query = "SELECT p.id, p.category, p.pack FROM presets p JOIN renders r ON r.preset_id = p.id WHERE p.category IS NOT NULL AND r.status = 'ok'"
    rows = {r["id"]: r for r in db.execute(query)}
    stored = stored.only(rows)
    truth, packs = (np.array([rows[i][column] for i in stored.ids.tolist()]) for column in ("category", "pack"))
    table = analyze.similarities(stored.vectors)
    elsewhere = np.where(packs[:, None] == packs[None], -1, table)  # harder: no help from the same pack
    named = truth != "other"
    print(f"{len(truth)} typed presets, {named.sum()} without 'other'\n\nRight answers, 'other' left out:")
    print(f"  {'always bass':30s} {(truth[named] == 'bass').mean():.0%}")

    model, kinds = clap.Clap(settings.model), np.array(list(TYPE_SENTENCES))
    sentences = np.array([model.text(s).mean(axis=0) for s in TYPE_SENTENCES.values()])
    heard = stored.vectors @ (sentences / np.linalg.norm(sentences, axis=1, keepdims=True)).T
    heard = (heard - heard.mean(axis=0)) / heard.std(axis=0)
    print(f"  {'text against audio':30s} {(kinds[heard.argmax(axis=1)] == truth)[named].mean():.0%}")

    votes = {"vote, all packs": analyze.vote(table, truth, settings.voters), "vote, other packs only": analyze.vote(elsewhere, truth, settings.voters)}
    for label, (found, _) in votes.items():
        print(f"  {label:30s} {(found == truth)[named].mean():.0%}")
    for label, (found, share) in votes.items():
        clear = share >= settings.min_share
        print(f"\n{label}, at least {settings.min_share:.0%} of {settings.voters} votes: type, guesses, right")
        for kind in np.unique(found[clear]):
            chosen = clear & (found == kind)
            print(f"  {kind:6s} {chosen.sum():4d}  {(truth[chosen] == kind).mean():.0%}{'  (used)' if kind in settings.guessed_types else ''}")
        chosen = clear & np.isin(found, settings.guessed_types)
        print(f"  used types together: {(found == truth)[chosen].mean():.0%} right")


def page() -> None:
    db, settings = analyze.connect(), analyze.Settings.load()
    stored = analyze.Embeddings.load(analyze.embeddings_path(PLUGIN))
    rows = db.execute(
        "SELECT p.id, p.name, p.pack, p.path, t.category, t.category_source, r.reason, s.brightness_hz, s.attack_s, s.sustain_s, s.x, s.y"
        " FROM sounds s JOIN presets p ON p.id = s.preset_id JOIN renders r ON r.preset_id = p.id JOIN preset_types t ON t.preset_id = p.id"
        " WHERE p.plugin = ? AND s.x IS NOT NULL ORDER BY p.id",
        (PLUGIN,),
    ).fetchall()
    place = {r["id"]: n for n, r in enumerate(rows)}
    near = {i: [] for i in place}
    for i, neighbour in db.execute("SELECT preset_id, neighbour_id FROM neighbours WHERE rank <= ? ORDER BY preset_id, rank", (SHOWN,)):
        if i in near:
            near[i].append(place[neighbour])
    model = clap.Clap(settings.model)
    data = {
        "points": [
            {
                "i": r["id"],
                "n": r["name"],
                "p": r["pack"],
                "c": r["category"] or "",
                "g": int(r["category_source"] == "guessed"),
                "s": 1 if r["path"].lower().endswith(".fxp") else 2,
                "w": french(r["reason"]),
                "b": round(r["brightness_hz"]),
                "a": round(r["attack_s"], 3),
                "d": round(r["sustain_s"], 2),
                "x": round(r["x"], 4),
                "y": round(r["y"], 4),
                "nn": near[r["id"]],
            }
            for r in rows
        ],
        "quiz": random.Random(QUIZ_SEED).sample(range(len(rows)), 10),
        "searches": [{"label": label, "text": text, "found": [place[i] for i, _ in analyze.search(stored, model, text, 8)]} for label, text in SEARCHES.items()],
    }
    sounds = REPORTS / "sounds"  # a link, so that the page plays the renders without copying them
    if not sounds.is_symlink():
        sounds.symlink_to(Path("..") / "renders" / PLUGIN)
    missing = [r["id"] for r in rows if not (sounds / f"{r['id']}.flac").exists()]
    template = Path(__file__).with_name("phase3_map.html").read_text()
    (REPORTS / "map.html").write_text(template.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")))
    print(f"{len(rows)} presets, {len(missing)} without audio, {dict(Counter(r['category'] or 'no type' for r in rows))}")
    print("to judge:", ", ".join(rows[n]["name"] for n in data["quiz"]))
    print("report:", REPORTS / "map.html")


if __name__ == "__main__":
    command = {"types": types, "map": page}.get(sys.argv[1] if len(sys.argv) == 2 else "")
    if not command:
        sys.exit(__doc__)
    command()
