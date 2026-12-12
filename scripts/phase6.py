"""Phase 6: render the Vital presets, with a listening page.

Usage: .venv/bin/python scripts/phase6.py sample      data/sample/vital, in a database of its own
       .venv/bin/python scripts/phase6.py full        the whole Vital library, into data/sidus.db
       .venv/bin/python scripts/phase6.py neighbours  after sidus.refresh: 12 presets and their closest sounds
"""

from __future__ import annotations

import html
import json
import os
import random
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from phase2 import KINDS, player

from sidus import batch, config, index
from sidus.adapters.vital import VitalAdapter, library
from sidus.reasons import french

DATA = config.data_dir()
GOAL = 0.97


def protected_files() -> dict[str, tuple[int, int]]:
    """Size and mtime of every file of Vital's library and of its own settings."""
    roots = [library(), Path.home() / "Library" / "Application Support" / "vital"]
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for root in roots for p in root.rglob("*") if p.is_file()}


def neighbours(count: int = 12, shown: int = 6) -> Path:
    """A page to judge by ear whether the closest sounds across the two synths belong together:
    8 Vital presets and 4 Serum presets that have a Vital one among their closest, at random."""
    from sidus import mapdata

    points = {p["i"]: p for p in json.loads(mapdata.map_path().read_text())["points"]}
    synth = {1: "Serum 1", 2: "Serum 2", 3: "Vital"}
    rng = random.Random(6)
    vital = sorted(i for i, p in points.items() if p["s"] == 3)
    mixed = sorted(i for i, p in points.items() if p["s"] != 3 and any(points[n]["s"] == 3 for n in p["nn"][:shown]))
    chosen = rng.sample(vital, count * 2 // 3) + rng.sample(mixed, count - count * 2 // 3)
    links = DATA / "reports" / "renders"  # the page plays the renders where they are
    if not links.exists():
        os.symlink(Path("..") / "renders", links)
    db = batch.connect()
    plugin = dict(db.execute("SELECT id, plugin FROM presets"))
    esc = html.escape

    def sound(i: int, rank: str = "") -> str:
        p = points[i]
        label = f"{rank}{esc(p['n'])} <small>{synth[p['s']]} · {esc(p['p'] or 'sans pack')} · {esc(KINDS.get(p['c'] or None, 'sans type'))}</small>"
        return f"<li><span>{label}</span><audio controls preload=none src='renders/{plugin[i]}/{i}.flac'></audio></li>"

    blocks = []
    for number, i in enumerate(chosen, 1):
        near = points[i]["nn"][:shown]
        mix = sum(points[n]["s"] != points[i]["s"] for n in near)
        blocks.append(f"<section><h2>{number}. {esc(points[i]['n'])}</h2><p>{mix} voisins sur {len(near)} viennent de l'autre synthé.</p>"
                      f"<ol class=first>{sound(i)}</ol><ol>{''.join(sound(n, f'{rank}. ') for rank, n in enumerate(near, 1))}</ol></section>")
    page = DATA / "reports" / "vital_neighbours.html"
    page.write_text(f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><title>Sidus, Vital et Serum : les voisins</title>
<meta name="viewport" content="width=device-width">
<style>
:root {{ color-scheme: light dark; --line: light-dark(#d5d5da, #3b3b42); --soft: light-dark(#5f6068, #a5a6ae); }}
body {{ font: 16px/1.5 system-ui; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.15rem; margin: 0; }} section {{ border: 1px solid var(--line); border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
section > p {{ margin: .2rem 0 .6rem; color: var(--soft); font-size: .9rem; }}
ol {{ list-style: none; padding: 0; margin: 0; }} li {{ display: grid; grid-template-columns: 1fr 18rem; gap: .8rem; align-items: center; padding: .2rem 0; }}
ol.first li {{ font-weight: 600; border-bottom: 1px solid var(--line); padding-bottom: .5rem; margin-bottom: .3rem; }}
small {{ color: var(--soft); font-weight: normal; }} audio {{ width: 100%; height: 2rem; }}
</style>
<h1>Vital et Serum sur la même carte : les voisins</h1>
<p>{count} presets tirés au hasard : 8 Vital, et 4 Serum qui ont un preset Vital parmi leurs plus proches. Sous chacun,
ses {shown} sons les plus proches, comme dans « Proches de ». Écoute le preset, puis ses voisins : se ressemblent-ils ?</p>
{''.join(blocks)}
</html>""")
    return page


def main() -> int:
    stage = sys.argv[1] if len(sys.argv) == 2 else ""
    if stage == "neighbours":
        print("report:", neighbours())
        return 0
    if stage not in ("sample", "full"):
        sys.exit(__doc__)
    settings, workers = batch.Settings.load(), config.load()["batch"]["workers"]
    before = protected_files()

    def log(message: str) -> None:
        print(message, flush=True)

    if stage == "sample":
        adapter = VitalAdapter(DATA / "sample" / "vital")
        out, db_file = DATA / "renders" / "phase6_sample", DATA / "work" / "phase6_sample.db"
        shutil.rmtree(out, ignore_errors=True)  # this step always starts over
        db_file.unlink(missing_ok=True)
        db = batch.connect(db_file)
    else:
        adapter = VitalAdapter()
        out, db = batch.renders_dir(adapter), batch.connect()
    found = index.update(db, adapter)
    log(f"index: {found}")
    ids = {r["id"] for r in db.execute("SELECT id FROM presets WHERE plugin = 'vital' AND status = 'indexed'")}

    summary = batch.run(db, adapter, settings, out, workers, only=ids, log=log)
    log(f"rendered in {summary.seconds:.0f} s: {summary}")
    checked, differences = batch.verify(db, adapter, settings, out, only=ids, count=None if stage == "sample" else 40, log=log)
    after = protected_files()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))

    rows = [
        dict(r) for r in db.execute(
            "SELECT p.name, p.path, p.pack, p.category, p.tags, r.* FROM renders r JOIN presets p ON p.id = r.preset_id"
            " WHERE p.plugin = 'vital' AND p.status = 'indexed' ORDER BY p.name"
        )
    ]
    correct = sum(r["status"] == "ok" for r in rows) / max(1, len(rows))
    conversions = Counter()
    for r in rows:
        for name, (asked, reported) in (json.loads(r["read_back"] or "{}").get("mismatches") or {}).items():
            conversions[(name, asked, reported)] += 1
    checks = {
        f"Tous les presets ont un résultat ({len(rows)} sur {len(ids)})": len(rows) == len(ids),
        f"Au moins {GOAL:.0%} de rendus corrects ({correct:.1%})": correct >= GOAL,
        f"Rendus identiques une fois refaits un par un ({checked} presets vérifiés, {len(differences)} écart)": not differences,
        f"Bibliothèque et réglages de Vital inchangés ({len(before)} fichiers comparés)": not changed,
    }
    with tempfile.TemporaryDirectory() as tmp:
        init = Path(tmp) / "init.flac"
        import soundfile

        soundfile.write(init, batch._init_sound(adapter, settings), settings.protocol.sample_rate, format="FLAC")
        init_player = player(init)
    report = DATA / "reports" / f"vital_{stage}.html"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(page(stage, rows, checks, conversions, summary, out, init_player))

    for r in rows:
        if r["status"] != "ok":
            print(f"{r['status']:8s} {r['preset_id']:5d} {r['name']}: {r['reason']}")
    for (name, asked, reported), count in conversions.most_common():
        print(f"read back differs: {name} {asked} -> {reported} in {count} presets")
    for label, passed in checks.items():
        print("OK  " if passed else "FAIL", label)
    if changed:
        print("changed files:", changed[:20])
    print("report:", report)
    return 0 if all(checks.values()) else 1


def page(stage: str, rows: list[dict], checks: dict, conversions: Counter, summary: batch.Summary, out: Path, init_player: str) -> str:
    esc = html.escape

    def card(r: dict) -> str:
        style = ", ".join(json.loads(r["tags"])) or "sans style"
        head = f"<h3>{esc(r['name'])}</h3><p class=file>{esc(r['pack'] or 'échantillon')}, style Vital : {esc(style)}</p>"
        note = f"<p class=bad>{esc(french(r['reason']))}</p>" if r["reason"] else ""
        if r["status"] == "failed":
            return f"<article>{head}{note}</article>"
        return f"<article>{head}{player(out / (str(r['preset_id']) + '.flac'))}{note}<p>Niveau d'origine {r['lufs']:.1f} LUFS, gain {r['gain_db']:+.1f} dB</p></article>"

    def section(title: str, items: list[dict]) -> str:
        return f"<h2>{title} ({len(items)})</h2><div class=grid>{''.join(map(card, items))}</div>" if items else ""

    groups = defaultdict(list)
    for r in rows:
        if r["status"] != "failed":
            groups[r["category"]].append(r)
    listen = "".join(section(title, groups[kind]) for kind, title in KINDS.items())
    facts = [
        f"{sum(r['status'] == 'ok' for r in rows)} corrects, {sum(r['status'] == 'flagged' for r in rows)} à vérifier,"
        f" {sum(r['status'] == 'failed' for r in rows)} en échec.",
        f"{summary.ok + summary.flagged + summary.failed} presets rendus en {summary.seconds:.0f} s." if summary.seconds else "Rien à refaire pendant ce passage.",
    ]
    converted = "".join(f"<li><code>{esc(n)}</code> : {a} demandé, {b} relu, dans {c} presets</li>" for (n, a, b), c in conversions.most_common())
    checks_html = "".join(f"<li class={'good' if v else 'bad'}>{'OK' if v else 'Échec'} : {esc(k)}</li>" for k, v in checks.items())
    title = {"sample": "échantillon", "full": "bibliothèque complète"}[stage]
    return f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><title>Sidus, Vital : {title}</title>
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
<h1>Vital : {title}</h1>
<p>Chaque preset joue la même note que pour Serum (do 3, tenue 2 s, puis 4 s de relâchement), au même volume.
Écoute surtout si le son ressemble à ce que le nom et le style promettent.</p>
<ul>{checks_html}</ul>
<ul>{''.join(f'<li>{f}</li>' for f in facts)}</ul>
<h2>Le son de Vital sans preset, pour comparer</h2>{init_player}
{f"<h2>Réglages que Vital relit autrement</h2><p>Vital met à jour les vieux presets en les ouvrant.</p><ul>{converted}</ul>" if converted else ""}
{section("En échec", [r for r in rows if r["status"] == "failed"])}
{listen}
</html>"""


if __name__ == "__main__":
    sys.exit(main())
