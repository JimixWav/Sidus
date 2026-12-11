"""Phase 0 feasibility run: render a few presets, check them, write the report.

Usage: .venv/bin/python scripts/phase0.py
"""

from __future__ import annotations

import base64
import html
import io
import json
import sys
from itertools import combinations
from pathlib import Path

import numpy as np
import soundfile

from nebula import config, measure
from nebula.adapters.base import RenderProtocol
from nebula.render import render_isolated

TAKES = 4
SAMPLE = config.data_dir() / "sample" / "serum2"
TEMPLATES = config.ROOT / config.load()["paths"]["fl_templates"]
RENDERS = config.data_dir() / "renders" / "phase0"
REPORT = config.data_dir() / "reports" / "phase0.html"

# (id, label, role, file). Only the "judge" presets decide go / no-go.
JOBS = [
    ("init", "Init", "référence", None),
    ("bass", "Basse", "jugé", SAMPLE / "RKU_S2B1_bass_lead_reese_sqez.SerumPreset"),
    ("lead", "Lead", "jugé", SAMPLE / "LD_-_Knife_Edge.SerumPreset"),
    ("pad", "Pad", "jugé", SAMPLE / "PD - Big Analog Pad.SerumPreset"),
    ("pluck", "Pluck", "jugé", SAMPLE / "PL - Glowing Pluck.SerumPreset"),
    ("fx", "FX", "jugé", SAMPLE / "TSP_S2CJ_FX_warning.SerumPreset"),
    ("horn", "Horn (sample embarqué)", "contrôle", SAMPLE / "TSP_SOV2_Horn_themegahorn.SerumPreset"),
    ("riser", "Riser (données embarquées, 18 Mo)", "contrôle", SAMPLE / "TSP_S2LD_FX_darknightriser.SerumPreset"),
    ("fl_reese", "Reese, état enregistré par FL", "contrôle", TEMPLATES / "Serum2_ReeseBass.fst"),
]


def snapshot() -> dict[str, tuple[int, int]]:
    """Size and mtime of every file in both Serum libraries, to prove we changed nothing."""
    roots = [Path(config.load()[synth]["presets"]).parent for synth in ("serum2", "serum1")]
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for root in roots for p in root.rglob("*") if p.is_file()}


def playback_copy(audio: np.ndarray, rate: int) -> tuple[str, float]:
    """16-bit copy as a data URI, so that the report is one self-contained file.

    Turned down only if it would clip. Returns the URI and the gain in dB."""
    gain = min(1.0, 0.97 / float(np.abs(audio).max() or 1.0))
    buffer = io.BytesIO()
    soundfile.write(buffer, audio * gain, rate, format="WAV", subtype="PCM_16")
    return "data:audio/wav;base64," + base64.b64encode(buffer.getvalue()).decode(), measure.dbfs(gain)


def main() -> int:
    protocol = RenderProtocol(**config.load()["protocol"])
    rate = protocol.sample_rate
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    before = snapshot()

    rows, takes, players = [], {}, {}
    for key, label, role, path in JOBS:
        files = [RENDERS / f"{key}_{n}.wav" for n in range(1, TAKES + 1)]
        # Timed on its own, as a batch would run it; the takes then run in one process.
        result = render_isolated("serum2", path, files[0], protocol)
        if result.ok:
            again = render_isolated("serum2", path, files[0], protocol, extra_takes=tuple(files[1:]))
            result = result if again.ok else again
        row = {"key": key, "label": label, "role": role, "file": path.name if path else "état par défaut du plugin"}
        if not result.ok:
            rows.append(row | {"ok": False, "reason": result.reason})
            print(f"{key:9s} FAILED {result.reason}")
            continue
        takes[key] = [soundfile.read(f, always_2d=True)[0] for f in files]
        first = takes[key][0]
        players[key], gain = playback_copy(first, rate)
        row |= {
            "ok": True,
            "seconds": round(result.seconds, 2),
            "rms": measure.rms_dbfs(first),
            "peak": measure.peak_dbfs(first),
            "tail": measure.rms_dbfs(first[-rate // 10 :]),
            "gain": gain,
            "read_back": result.info["read_back"],
            "variation": max(measure.spectral_distance(a, b, rate) for a, b in combinations(takes[key], 2)),
        }
        rows.append(row)

    keys = list(takes)
    # Smallest distance over every pair of takes: the least favourable comparison.
    distance = {a: {a: 0.0} for a in keys}
    for a, b in combinations(keys, 2):
        distance[a][b] = distance[b][a] = min(measure.spectral_distance(x, y, rate) for x in takes[a] for y in takes[b])
    unchanged = snapshot() == before

    judged = [r for r in rows if r["role"] != "contrôle"]
    ok = [r for r in judged if r["ok"]]
    # Two presets differ when they are further apart than either one is from itself.
    pairs = [(distance[a["key"]][b["key"]], max(a["variation"], b["variation"]), a["label"], b["label"]) for a, b in combinations(ok, 2)]
    tightest = min(pairs, key=lambda p: p[0] - p[1])
    checks = {
        "Tous les rendus jugés ont abouti": len(ok) == len(judged),
        f"Aucun rendu muet (RMS > {measure.SILENCE_DBFS:.0f} dBFS)": all(r["rms"] > measure.SILENCE_DBFS for r in rows if r["ok"]),
        f"Rendus différents entre eux et de l'init (cas le plus serré : {tightest[2]} / {tightest[3]}, {tightest[0]:.1f} dB d'écart contre {tightest[1]:.1f} dB de variation propre)": all(d > v for d, v, _, _ in pairs),
        "Serum confirme chaque état appliqué (aucun paramètre différent)": all(not r["read_back"]["mismatches"] for r in rows if r["ok"] and r["read_back"]),
        f"Bibliothèque Serum inchangée ({len(before)} fichiers comparés)": unchanged,
    }
    RENDERS.joinpath("results.json").write_text(json.dumps({"rows": rows, "distance": distance, "checks": checks}, indent=1, ensure_ascii=False))
    REPORT.write_text(page(rows, players, distance, checks, protocol))

    for r in rows:
        if r["ok"]:
            rb = r["read_back"] or {}
            others = [distance[r["key"]][k] for k in keys if k != r["key"]]
            print(f"{r['key']:9s} {r['seconds']} s rms {r['rms']:6.1f} peak {r['peak']:5.1f} tail {r['tail']:6.1f} variation {r['variation']:4.1f} init {distance[r['key']]['init']:5.1f} nearest {min(others):5.1f} params {rb.get('matched')}/{rb.get('expected')} omitted {rb.get('omitted')} mismatch {rb.get('mismatches')}")
    for label, passed in checks.items():
        print("OK  " if passed else "FAIL", label)
    return 0 if all(checks.values()) else 1


def page(rows: list[dict], players: dict[str, str], distance: dict, checks: dict, protocol: RenderProtocol) -> str:
    esc = html.escape
    cards = []
    for r in rows:
        head = f"<h2>{esc(r['label'])} <small>{esc(r['role'])}</small></h2><p class=file>{esc(r['file'])}</p>"
        if not r["ok"]:
            cards.append(f"<article>{head}<p class=bad>Échec : {esc(r['reason'])}</p></article>")
            continue
        note = f" Lecture atténuée de {-r['gain']:.1f} dB pour ne pas saturer." if r["gain"] < -0.05 else ""
        cards.append(
            f"<article>{head}<audio controls preload=metadata src='{players[r['key']]}'></audio>"
            f"<p>RMS {r['rms']:.1f} dBFS, crête {r['peak']:+.1f} dBFS, rendu en {r['seconds']:.2f} s.{note}</p></article>"
        )
    keys = list(distance)
    labels = {r["key"]: r["label"].split(" (")[0].split(",")[0] for r in rows}
    cells = "".join(
        f"<tr><th>{esc(labels[a])}</th>"
        + "".join(f"<td>{'–' if a == b else format(distance[a][b], '.1f')}</td>" for b in keys)
        + f"<td>{next(r['variation'] for r in rows if r['key'] == a):.1f}</td></tr>"
        for a in keys
    )
    checks_html = "".join(f"<li class={'good' if v else 'bad'}>{'OK' if v else 'Échec'} : {esc(k)}</li>" for k, v in checks.items())
    return f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><title>Nebula+ phase 0</title>
<meta name="viewport" content="width=device-width">
<style>
:root {{ color-scheme: light dark; --line: light-dark(#d5d5da, #3b3b42); --soft: light-dark(#5f6068, #a5a6ae); }}
body {{ font: 16px/1.5 system-ui; max-width: 62rem; margin: 2rem auto; padding: 0 1rem; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.05rem; margin: 0; }}
small, .file {{ color: var(--soft); font-weight: 400; }} .file {{ margin: 0 0 .6rem; font-size: .85rem; overflow-wrap: anywhere; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(19rem, 1fr)); gap: 1rem; }}
article {{ border: 1px solid var(--line); border-radius: 8px; padding: 1rem; }} article p:last-child {{ margin: .5rem 0 0; font-size: .9rem; }}
audio {{ width: 100%; }} .scroll {{ overflow-x: auto; }}
table {{ border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: .9rem; }}
th, td {{ padding: .35rem .6rem; border-bottom: 1px solid var(--line); text-align: right; }} tr > th:first-child {{ text-align: left; }}
.good {{ color: light-dark(#17703a, #6fd08f); }} .bad {{ color: light-dark(#b3261e, #ff8a80); }}
</style>
<h1>Phase 0 : Serum 2 rendu sans FL Studio</h1>
<ul>{checks_html}</ul>
<h1>À comparer dans FL Studio</h1>
<ol>
<li>Tempo à {protocol.bpm:.0f} BPM, un canal Serum 2, aucun effet sur la piste du mixeur ni sur le master.</li>
<li>Charger le même preset dans Serum 2 (le nom du fichier est sous chaque titre).</li>
<li>Dans le piano roll, une seule note <b>C4</b> (MIDI {protocol.note}, FL l'affiche une octave plus haut), vélocité {protocol.velocity} sur 127, d'une durée d'une mesure ({protocol.hold_s:.0f} s).</li>
<li>Comparer le timbre, l'attaque et la queue. Le volume peut différer, et certains presets changent un peu à chaque note.</li>
</ol>
<div class=grid>{''.join(cards)}</div>
<h1>Distance spectrale (dB)</h1>
<p>Plus le nombre est grand, plus les sons diffèrent. Chaque preset est rendu {TAKES} fois et on garde ici l'écart le plus faible. La dernière colonne donne l'écart le plus fort entre deux prises du même preset : c'est la part du hasard.</p>
<div class=scroll><table><tr><th></th>{''.join(f'<th>{esc(labels[k])}</th>' for k in keys)}<th>Même preset</th></tr>{cells}</table></div>
</html>"""


if __name__ == "__main__":
    sys.exit(main())
