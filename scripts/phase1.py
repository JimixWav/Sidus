"""Phase 1: index the Serum libraries and write the report.

Usage: .venv/bin/python scripts/phase1.py
"""

from __future__ import annotations

import html
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from phase0 import snapshot

from nebula import config, index
from nebula.adapters.serum2 import SERUM1_PACK, Serum2Adapter
from nebula.categories import TYPES

REPORT = config.data_dir() / "reports" / "phase1.html"

# Serum's own browser categories, translated to our types. They are an independent
# answer sheet for the rules, never a source of the index.
SERUM_CATEGORIES = {
    "bass": ["Bass", "808", "Modulated Bass", "Wobble", "Acid"],
    "lead": ["Lead", "Hoover", "Sawtooth"],
    "pad": ["Pad", "Soundscape", "Choir", "String"],
    "pluck": ["Pluck", "Mallet", "Guitar"],
    "keys": ["Keyboard", "Elec.Piano", "Piano", "Organ", "Bell"],
    "fx": ["SFX", "Downlift"],
    "perc": ["Drum", "Drumkit", "Snare"],
    "seq": ["Arpeggio", "Seq", "Loop"],
    "chord": ["Chord", "Hit/Stab"],
    "other": ["Synth", "Brass", "Orchestra", "Woodwind", "Vocal", "Instrument", "Template", "SerumFX"],
}
EXPECTED = {serum: kind for kind, names in SERUM_CATEGORIES.items() for serum in names}


def serum_categories(root: Path) -> dict[str, str]:
    """Preset path -> category in Serum's browser database.

    `immutable=1` matters: it forbids SQLite from creating lock or journal files next
    to the database, inside the read-only library."""
    uri = (root.parent / "System" / "presets.db").as_uri() + "?mode=ro&immutable=1"
    db = sqlite3.connect(uri, uri=True)
    rows = db.execute("SELECT location, name, file_ext, category FROM Presets JOIN Locations USING (location_id)")
    return {str(root / location / f"{name}.{ext}"): category for location, name, ext, category in rows if category}


def main() -> int:
    adapter = Serum2Adapter()
    before = snapshot()
    db = index.connect()
    first = index.update(db, adapter, full=True)
    second = index.update(db, adapter)
    rows = [dict(r) for r in db.execute("SELECT * FROM presets WHERE plugin = 'serum2' AND status != 'missing' ORDER BY path")]
    answers = serum_categories(adapter.root)
    unchanged = snapshot() == before

    compared = [(r, answers[r["path"]]) for r in rows if r["path"] in answers]
    disagreements = [(r, serum) for r, serum in compared if EXPECTED.get(serum) != r["category"]]
    files = len(adapter.scan())
    errors = [r for r in rows if r["status"] == "error"]
    checks = {
        f"{files} fichiers trouvés = {len(rows)} en base + {len(first.ignored)} écartés": files == len(rows) + len(first.ignored),
        f"Aucun fichier illisible ({len(errors)})": not errors,
        "Un second passage ne trouve rien à refaire": second.unchanged == len(rows) and not (second.new or second.updated or second.missing),
        f"Bibliothèques Serum 1 et Serum 2 inchangées ({len(before)} fichiers comparés)": unchanged,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(page(rows, first, checks, disagreements, len(compared)))

    for kind, count in Counter(r["category"] or "(none)" for r in rows).most_common():
        print(f"{kind:8s} {count}")
    print("sources", dict(Counter(r["category_source"] for r in rows)), "status", dict(Counter(r["status"] for r in rows)))
    print(f"agreement with Serum: {len(compared) - len(disagreements)} / {len(compared)}")
    for label, passed in checks.items():
        print("OK  " if passed else "FAIL", label)
    return 0 if all(checks.values()) else 1


def page(rows: list[dict], summary: index.Summary, checks: dict, disagreements: list, compared: int) -> str:
    esc = html.escape

    def table(head: list[str], body: list[list]) -> str:
        line = lambda tag, cells: "<tr>" + "".join(f"<{tag}>{esc(str(c))}</{tag}>" for c in cells) + "</tr>"
        return f"<div class=scroll><table>{line('th', head)}{''.join(line('td', cells) for cells in body)}</table></div>"

    def place(row: dict) -> str:
        return " / ".join(filter(None, (row["pack"], row["folder"])))

    ready = Counter(r["category"] for r in rows if r["status"] == "indexed")
    waiting = Counter(r["category"] for r in rows if r["status"] != "indexed")
    kinds = sorted(TYPES, key=lambda k: -(ready[k] + waiting[k])) + [None]
    by_type = [[k or "sans type", ready[k], waiting[k], ready[k] + waiting[k]] for k in kinds]
    by_type.append(["total", sum(ready.values()), sum(waiting.values()), len(rows)])
    origins = Counter(
        "Usine de Serum 1 (.fxp)" if r["pack"] == SERUM1_PACK else "Bibliothèque Serum 2, " + (".fxp" if r["path"].lower().endswith(".fxp") else ".SerumPreset")
        for r in rows
    )
    sources = Counter(r["category_source"] for r in rows)
    source_labels = {"tag": "tag", "name": "nom", "folder": "dossier", "none": "aucun indice"}
    untyped = defaultdict(list)
    for r in rows:
        if not r["category"]:
            untyped[place(r)].append(r["name"])
    statuses = Counter((r["status"], r["status_reason"]) for r in rows)
    checks_html = "".join(f"<li class={'good' if v else 'bad'}>{'OK' if v else 'Échec'} : {esc(k)}</li>" for k, v in checks.items())
    return f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><title>Nebula+ phase 1</title>
<meta name="viewport" content="width=device-width">
<style>
:root {{ color-scheme: light dark; --line: light-dark(#d5d5da, #3b3b42); }}
body {{ font: 16px/1.5 system-ui; max-width: 62rem; margin: 2rem auto; padding: 0 1rem; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.15rem; margin-top: 2rem; }} .scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: .9rem; }}
th, td {{ padding: .35rem .8rem .35rem 0; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
.good {{ color: light-dark(#17703a, #6fd08f); }} .bad {{ color: light-dark(#b3261e, #ff8a80); }}
</style>
<h1>Phase 1 : index Serum</h1>
<ul>{checks_html}</ul>
<h2>Presets par type</h2>
{table(["Type", "Prêts à rendre", "Non rendables", "Total"], by_type)}
<h2>Presets par bibliothèque</h2>
{table(["Bibliothèque", "Presets"], [[k, n] for k, n in origins.most_common()])}
<h2>D'où vient le type</h2>
{table(["Source", "Presets"], [[source_labels[s], n] for s, n in sources.most_common()])}
<h2>Statuts</h2>
{table(["Statut", "Raison", "Presets"], [[s, reason, n] for (s, reason), n in statuses.most_common()])}
<h2>Sans type ({sum(map(len, untyped.values()))})</h2>
<p>Ni le nom, ni le dossier ne donnent d'indice. La phase 3 devinera leur type à partir du son.</p>
{table(["Dossier", "Presets"], [[k, ", ".join(v)] for k, v in sorted(untyped.items(), key=lambda x: -len(x[1]))])}
<h2>Comparaison avec Serum</h2>
<p>Serum range lui-même {compared} de ces presets. Mes règles donnent le même type pour {compared - len(disagreements)} d'entre eux. Les écarts :</p>
{table(["Preset", "Dossier", "Serum", "Nebula+"], [[r["name"], place(r), s, r["category"] or "sans type"] for r, s in disagreements])}
<h2>Fichiers écartés ({len(summary.ignored)})</h2>
{table(["Fichier", "Raison"], [[p.name, reason] for p, reason in summary.ignored])}
</html>"""


if __name__ == "__main__":
    sys.exit(main())
