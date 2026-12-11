"""Phase 2: render the library in three steps, each one with its own report.

Usage: .venv/bin/python scripts/phase2.py sample   data/sample/serum2, in a database of its own
       .venv/bin/python scripts/phase2.py fifty    50 varied presets, all checked one by one
       .venv/bin/python scripts/phase2.py full     the whole library, 200 presets checked one by one
"""

from __future__ import annotations

import base64
import html
import io
import random
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import soundfile

from phase0 import snapshot

from nebula import batch, config, index
from nebula.adapters.serum2 import Serum2Adapter

DATA = config.data_dir()
GOAL = 0.97
# Known special cases that the fifty must include: presets whose noise file is lost.
LOST_NOISE = ("PL_Music_box", "BASS - Space Lazer 1", "PAD - TRINITY 1", "KY Shopping at Night")
KINDS = {"bass": "Basses", "lead": "Leads", "pad": "Pads", "pluck": "Plucks", "keys": "Claviers", "fx": "Effets", "perc": "Percussions", "seq": "Séquences", "chord": "Accords", "other": "Autres", None: "Sans type"}


def protected_files() -> dict[str, tuple[int, int]]:
    """Size and mtime of both Serum libraries, plus Serum's own settings and licence files."""
    library = Path.home() / "Library"
    found = [library / "Preferences/Serum2Prefs.json", library / "Preferences/SerumPrefs.json"]
    for folder in ("com.xfer.serum2", "com.xferrecords.serum"):
        found += (library / "Application Support" / folder).rglob("*")
    return snapshot() | {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in found if p.is_file()}


def pick_fifty(db: sqlite3.Connection) -> set[int]:
    """25 presets per format, going round the types, plus the awkward cases."""
    rows = db.execute("SELECT id, name, path, category FROM presets WHERE status = 'indexed' ORDER BY sha1").fetchall()
    chosen = {r["id"] for r in rows if r["name"] in LOST_NOISE}
    chosen.add(max(rows, key=lambda r: Path(r["path"]).stat().st_size)["id"])
    for is_fxp in (True, False):
        groups = defaultdict(list)
        count = 0
        for r in rows:
            if r["path"].lower().endswith(".fxp") == is_fxp:
                if r["id"] in chosen:
                    count += 1
                else:
                    groups[r["category"]].append(r["id"])
        while count < 25:
            for kind in sorted(groups, key=str):
                if count < 25 and groups[kind]:
                    chosen.add(groups[kind].pop(0))
                    count += 1
    return chosen


def french(reason: str) -> str:
    for english, translation in {
        "silent": "muet",
        "invalid audio: NaN or infinite samples": "audio invalide",
        "missing file": "fichier introuvable",
        "parameters differ after loading": "paramètres différents après chargement",
        "sounds like the init preset": "presque identique à l'init",
        "runaway level": "niveau anormal",
        "timeout after": "délai dépassé :",
        "worker died": "Serum a planté",
        " dB apart": " dB d'écart",
        " peak)": " de crête)",
    }.items():
        reason = reason.replace(english, translation)
    return reason


def player(path: Path) -> str:
    """16-bit copy inside the page, so that the report is one self-contained file."""
    audio, rate = soundfile.read(path)
    buffer = io.BytesIO()
    soundfile.write(buffer, audio, rate, format="FLAC", subtype="PCM_16")
    return f"<audio controls preload=metadata src='data:audio/flac;base64,{base64.b64encode(buffer.getvalue()).decode()}'></audio>"


def main() -> int:
    stage = sys.argv[1] if len(sys.argv) == 2 else ""
    if stage not in ("sample", "fifty", "full"):
        sys.exit(__doc__)
    settings, workers = batch.Settings.load(), config.load()["batch"]["workers"]
    before = protected_files()

    def log(message: str) -> None:
        print(message, flush=True)

    if stage == "sample":
        adapter = Serum2Adapter(DATA / "sample" / "serum2")
        out, db_file = DATA / "renders" / "phase2_sample", DATA / "work" / "phase2_sample.db"
        shutil.rmtree(out, ignore_errors=True)  # this step always starts over
        db_file.unlink(missing_ok=True)
        db = batch.connect(db_file)
        index.update(db, adapter)
    else:
        adapter = Serum2Adapter()
        out, db = batch.renders_dir(adapter), batch.connect()
    everything = {r["id"] for r in db.execute("SELECT id FROM presets WHERE status = 'indexed'")}
    ids = pick_fifty(db) if stage == "fifty" else everything

    summary = batch.run(db, adapter, settings, out, workers, only=ids, log=log)
    log(f"rendered in {summary.seconds:.0f} s: {summary}")
    checked, differences = batch.verify(db, adapter, settings, out, only=ids, count=200 if stage == "full" else None, log=log)
    after = protected_files()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))

    rows = [dict(r) for r in db.execute("SELECT p.name, p.path, p.pack, p.category, r.* FROM renders r JOIN presets p ON p.id = r.preset_id WHERE p.status = 'indexed' ORDER BY p.name") if r["preset_id"] in ids]
    # The fifty hold every known lost noise on purpose: counting them would mean nothing.
    counted = [r for r in rows if stage != "fifty" or r["name"] not in LOST_NOISE]
    correct = sum(r["status"] == "ok" for r in counted) / len(counted)
    # Serum 1 differs now and then, within the normal variation of a preset (NOTES.md).
    wrong = [d for d in differences if not d["path"].lower().endswith(".fxp")]
    checks = {
        f"Tous les presets ont un résultat ({len(rows)} sur {len(ids)})": len(rows) == len(ids),
        f"Au moins {GOAL:.0%} de rendus corrects ({correct:.1%}{', sans les 4 bruits perdus ajoutés exprès' if stage == 'fifty' else ''})": correct >= GOAL,
        f"Rendus Serum 2 identiques une fois refaits un par un ({checked} presets vérifiés, {len(wrong)} écart)": not wrong,
        f"Bibliothèques et réglages de Serum inchangés ({len(before)} fichiers comparés)": not changed,
    }
    report = DATA / "reports" / f"phase2_{stage}.html"
    report.write_text(page(stage, rows, checks, differences, summary, out))

    for r in rows:
        if r["status"] != "ok":
            print(f"{r['status']:8s} {r['preset_id']:5d} {r['name']}: {r['reason']}")
    for label, passed in checks.items():
        print("OK  " if passed else "FAIL", label)
    if changed:
        print("changed files:", changed[:20])
    print("report:", report)
    if stage == "fifty" and summary.seconds:
        formats = Counter(Path(r["path"]).suffix.lower() for r in db.execute("SELECT path FROM presets WHERE status = 'indexed'"))
        mean = {s: sum(v) / len(v) for s in formats if (v := [r["seconds"] for r in rows if Path(r["path"]).suffix.lower() == s])}
        print(f"whole library, scaled from this run: {summary.seconds / len(ids) * len(everything) / 60:.1f} min; mean seconds {mean}")
    return 0 if all(checks.values()) else 1


def page(stage: str, rows: list[dict], checks: dict, differences: list[dict], summary: batch.Summary, out: Path) -> str:
    esc = html.escape

    def card(r: dict) -> str:
        head = f"<h3>{esc(r['name'])}</h3><p class=file>{esc(r['pack'] or 'échantillon')}, {'Serum 1' if r['path'].lower().endswith('.fxp') else 'Serum 2'}</p>"
        note = f"<p class=bad>{esc(french(r['reason']))}</p>" if r["reason"] else ""
        if r["status"] == "failed":
            return f"<article>{head}{note}</article>"
        cut = f", encore {r['tail_dbfs']:.0f} dBFS à la fin" if r["tail_dbfs"] > -60 else ""
        return f"<article>{head}{player(out / (str(r['preset_id']) + '.flac'))}{note}<p>Niveau d'origine {r['lufs']:.1f} LUFS, crête {r['peak_dbfs']:+.1f} dBFS, gain {r['gain_db']:+.1f} dB{cut}</p></article>"

    def section(title: str, items: list[dict], intro: str = "") -> str:
        return f"<h2>{title} ({len(items)})</h2>{intro}<div class=grid>{''.join(map(card, items))}</div>" if items else ""

    ok = [r for r in rows if r["status"] == "ok"]
    if stage == "full":
        heard = sorted(random.Random(0).sample(ok, min(40, len(ok))), key=lambda r: r["name"])
        listen = section("À écouter, 40 presets au hasard", heard)
    else:
        groups = defaultdict(list)
        for r in ok:
            groups[r["category"]].append(r)
        listen = "".join(section(title, groups[kind]) for kind, title in KINDS.items())
    cut = sum(r["status"] != "failed" and r["tail_dbfs"] > -60 for r in rows)
    quiet = sum(r["status"] != "failed" and r["lufs"] + r["gain_db"] < -18.5 for r in rows)
    facts = [
        f"{len(ok)} corrects, {sum(r['status'] == 'flagged' for r in rows)} à vérifier, {sum(r['status'] == 'failed' for r in rows)} en échec.",
        f"{summary.ok + summary.flagged + summary.failed} presets rendus en {summary.seconds / 60:.1f} min." if summary.seconds else "Rien à refaire pendant ce passage.",
        f"{cut} presets sonnent encore au-dessus de -60 dBFS à la fin, 4 s après la note.",
        f"{quiet} presets restent plus de 0,5 dB sous le volume cible, car leurs crêtes touchent la limite.",
    ]
    moved = "".join(
        f"<li>{esc(d['name'])} : " + ("le rendu a échoué" if d["lufs_change"] is None else f"{d['lufs_change']:+.1f} dB, distance spectrale {d['spectral_distance']:.1f} dB") + "</li>" for d in differences
    )
    checks_html = "".join(f"<li class={'good' if v else 'bad'}>{'OK' if v else 'Échec'} : {esc(k)}</li>" for k, v in checks.items())
    title = {"sample": "échantillon", "fifty": "50 presets variés", "full": "bibliothèque complète"}[stage]
    return f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><title>Nebula+ phase 2, {title}</title>
<meta name="viewport" content="width=device-width">
<style>
:root {{ color-scheme: light dark; --line: light-dark(#d5d5da, #3b3b42); --soft: light-dark(#5f6068, #a5a6ae); }}
body {{ font: 16px/1.5 system-ui; max-width: 72rem; margin: 2rem auto; padding: 0 1rem; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.2rem; margin: 2rem 0 .6rem; }} h3 {{ font-size: 1rem; margin: 0; overflow-wrap: anywhere; }}
.file {{ color: var(--soft); margin: 0 0 .6rem; font-size: .85rem; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(19rem, 1fr)); gap: 1rem; }}
article {{ border: 1px solid var(--line); border-radius: 8px; padding: 1rem; }} article p:last-child {{ margin: .5rem 0 0; font-size: .85rem; }}
audio {{ width: 100%; }}
.good {{ color: light-dark(#17703a, #6fd08f); }} .bad {{ color: light-dark(#b3261e, #ff8a80); }}
</style>
<h1>Phase 2 : {title}</h1>
<ul>{checks_html}</ul>
<ul>{''.join(f'<li>{f}</li>' for f in facts)}</ul>
{section("En échec", [r for r in rows if r["status"] == "failed"])}
{section("À vérifier", [r for r in rows if r["status"] == "flagged"], "<p>Le son est gardé, mais un contrôle a relevé quelque chose.</p>")}
{f"<h2>Différents une fois refaits seuls ({len(differences)})</h2><p>La version refaite seule remplace l'autre.</p><ul>{moved}</ul>" if moved else ""}
{listen}
</html>"""


if __name__ == "__main__":
    sys.exit(main())
