// The sound map of the plug-in. Data: data/plugin/map.json (sidus.mapdata), favourites and
// sound through the native functions of bridge.js. Built on the phase 3 page
// (scripts/phase3_map.html): grey points with three types at most in colour, the same scale on
// both axes, a click picks the nearest point.
"use strict";

const $ = q => document.querySelector(q);
const KINDS = { bass: "Basses", lead: "Leads", pad: "Pads", pluck: "Plucks", keys: "Claviers", fx: "Effets", perc: "Percussions", seq: "Séquences", chord: "Accords", other: "Autres", "": "Sans type" };
const ONE = { bass: "basse", lead: "lead", pad: "pad", pluck: "pluck", keys: "clavier", fx: "effet", perc: "percussion", seq: "séquence", chord: "accord", other: "autre", "": "sans type" };
const SYNTHS = { 2: "Serum 2", 1: "Serum 1", 3: "Vital" };  // "s" of each point (sidus.mapdata), in the order of the filter
const PAD = 18, HIT = 14, SHOWN = 10, MAX_ZOOM = 40, MAX_FOUND = 60;

const state = { colors: ["bass", "pad", "perc"], synth: 0, kind: null, pack: "", favOnly: false, newOnly: false, sel: 0, view: { k: 1, cx: 0, cy: 0 } };
let P = [], synthCount = 0, byId = new Map(), box = null, fav = new Set(), added = new Set();
let found = [], cursor = -1, history = [], playing = 0, hoverId = 0, drag = null;
const canvas = $("#map"), g = canvas.getContext("2d"), mini = $("#mini"), tip = $("#tip");

// ---------------------------------------------------------------- what is said of a sound
const kind = p => `${ONE[p.c]}${p.g ? " (deviné)" : ""}`;
const describe = p => [SYNTHS[p.s], kind(p), p.p || "sans pack"].join(" · ");
const host = p => p.s === 3 ? "Vital" : "Serum";  // the window that takes the preset
// Vital takes no dropped file (tried in FL on 2026-12-12, NOTES.md): its presets are copied by name.
const takesDrop = p => !p || p.s !== 3;
const plain = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

// ---------------------------------------------------------------- filters
const shown = p => (!state.synth || p.s === state.synth) && (state.kind === null || p.c === state.kind) && (!state.pack || p.p === state.pack)
  && (!state.favOnly || fav.has(p.i)) && (!state.newOnly || added.has(p.i));
// The closest sounds that pass the filters, among the 20 the analysis keeps.
const nearOf = p => p.nn.filter(i => byId.has(i) && shown(byId.get(i))).slice(0, SHOWN);

function search(text) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  return P.filter(p => shown(p) && words.every(w => p.haystack.includes(w))).map(p => p.i);  // all on the map, the first in the list
}

// ---------------------------------------------------------------- geometry: the map keeps the same scale on both axes
function frame() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const s = Math.min((w - 2 * PAD) / box.w, (h - 2 * PAD) / box.h) * state.view.k;
  return { w, h, s, at: p => [w / 2 + (p.x - state.view.cx) * s, h / 2 - (p.y - state.view.cy) * s] };
}
function toMap(x, y) { const f = frame(); return { x: state.view.cx + (x - f.w / 2) / f.s, y: state.view.cy - (y - f.h / 2) / f.s }; }
function zoom(factor, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {  // around a point that stays still
  const k = Math.min(MAX_ZOOM, Math.max(1, state.view.k * factor));
  if (k === 1) { state.view = { k, cx: box.x, cy: box.y }; }
  else { const m = toMap(x, y); state.view.k = k; const f = frame(); state.view.cx = m.x - (x - f.w / 2) / f.s; state.view.cy = m.y + (y - f.h / 2) / f.s; }
  tip.style.display = "none"; draw(); save();
}
function nearest(e) {
  const b = canvas.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top, { at } = frame();
  let best = 0, d = HIT ** 2;
  for (const p of P) { if (!shown(p)) continue; const [a, c] = at(p), q = (a - x) ** 2 + (c - y) ** 2; if (q < d) { d = q; best = p.i; } }
  return best;
}
function ready(c) { const r = devicePixelRatio, w = c.clientWidth, h = c.clientHeight, ctx = c.getContext("2d"); if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); } ctx.setTransform(r, 0, 0, r, 0, 0); ctx.clearRect(0, 0, w, h); return ctx; }
const ink = () => { const css = getComputedStyle(document.documentElement); return n => css.getPropertyValue(n).trim(); };

// ---------------------------------------------------------------- drawing
function draw() {
  if (!box) return;
  ready(canvas);
  const v = ink(), { w, h, at } = frame(), fill = ["--s1", "--s2", "--s3"].map(v), [dot, surface, dark, soft, gold] = ["--dot", "--surface", "--ink", "--soft", "--fav"].map(v);
  const r = Math.min(8, Math.min(3.6, Math.max(2, w / 240)) * Math.sqrt(state.view.k));
  const paint = (p, size, ring, line) => {
    const [x, y] = at(p); if (x < -20 || y < -20 || x > w + 20 || y > h + 20) return;
    const k = state.colors.indexOf(p.c), hollow = p.w !== "";
    g.beginPath(); g.arc(x, y, size, 0, 7); g.fillStyle = hollow ? surface : k < 0 ? dot : fill[k]; g.fill();
    g.lineWidth = line; g.strokeStyle = hollow && ring === surface ? soft : ring; g.stroke();
  };
  g.globalAlpha = .18;
  for (const p of P) if (!shown(p)) paint(p, r * .7, surface, .5);
  g.globalAlpha = 1;
  for (const coloured of [false, true]) for (const p of P) if (shown(p) && state.colors.includes(p.c) === coloured) paint(p, r, surface, 1);
  for (const p of P) if (shown(p) && fav.has(p.i)) paint(p, r, gold, 2);
  for (const i of found) paint(byId.get(i), r + 2, dark, 1.5);
  const sel = byId.get(state.sel);
  if (sel) {
    const near = nearOf(sel).map(i => byId.get(i));
    g.strokeStyle = dark; g.lineWidth = 1; g.globalAlpha = .45;
    for (const q of near) { g.beginPath(); g.moveTo(...at(sel)); g.lineTo(...at(q)); g.stroke(); }
    g.globalAlpha = 1;
    near.forEach(q => paint(q, r + 2, dark, 1.5));
    paint(sel, r + 5, dark, 2.5);
  }
  const heard = byId.get(playing);
  if (heard) { const [x, y] = at(heard); g.beginPath(); g.arc(x, y, r + 9, 0, 7); g.strokeStyle = fill[0]; g.lineWidth = 2; g.stroke(); }
  drawMini(v);
  const count = P.filter(shown).length;
  $("#empty").style.display = count ? "none" : "grid";
  $("#empty").textContent = count ? "" : !P.length ? "La carte est vide : clique sur « Rafraîchir »." : state.favOnly && !fav.size ? "Pas encore de favori : l'étoile à côté du nom d'un preset, ou la touche F." : "Aucun preset ne passe ces filtres.";
  $("#count").textContent = count === P.length ? `${P.length.toLocaleString("fr")} presets` : `${count.toLocaleString("fr")} sur ${P.length.toLocaleString("fr")} presets`;
}
function drawMini(v) {
  mini.style.display = state.view.k > 1 ? "block" : "none";
  if (state.view.k === 1) return;
  const m = ready(mini), size = mini.clientWidth, s = (size - 8) / Math.max(box.w, box.h), place = p => [size / 2 + (p.x - box.x) * s, size / 2 - (p.y - box.y) * s];
  m.fillStyle = v("--dot");
  for (const p of P) if (shown(p)) { const [x, y] = place(p); m.fillRect(x - .7, y - .7, 1.4, 1.4); }
  const f = frame(), a = place({ x: state.view.cx - f.w / 2 / f.s, y: state.view.cy + f.h / 2 / f.s }), b = place({ x: state.view.cx + f.w / 2 / f.s, y: state.view.cy - f.h / 2 / f.s });
  m.strokeStyle = v("--s1"); m.lineWidth = 1.5; m.strokeRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
}

// ---------------------------------------------------------------- sound, selection, favourites
async function listen(id) {
  if (!byId.has(id)) return;
  playing = id; mark(); draw();
  if (!await sidus.play(id)) flash(`Pas de rendu pour ${byId.get(id).n}.`);
}
function select(id, { play = true, remember = true } = {}) {
  if (!byId.has(id)) return;
  if (remember && state.sel && state.sel !== id) { history.push(state.sel); if (history.length > 100) history.shift(); }
  state.sel = id; cursor = -1;
  if (!onScreen(byId.get(id))) centreOn(byId.get(id));
  panel(); draw(); save();
  if (play) listen(id);
}
function onScreen(p) { const { w, h, at } = frame(), [x, y] = at(p); return x > 20 && y > 20 && x < w - 20 && y < h - 20; }
function centreOn(p) { if (state.view.k > 1) { state.view.cx = p.x; state.view.cy = p.y; } }
function back() { const id = history.pop(); if (id) select(id, { remember: false }); }
async function toggleFavourite(id) {
  if (!byId.has(id)) return;
  const ids = await sidus.setFavourite(id, !fav.has(id));
  if (!Array.isArray(ids)) { flash("Impossible d'enregistrer les favoris (voir data/logs/plugin.log)."); return; }
  const kept = cursor; fav = new Set(ids); favButton(); panel(); cursor = kept; mark(); draw();
}
function favButton() { $("#favCount").textContent = fav.size; $("#favOnly").setAttribute("aria-pressed", state.favOnly); }

// ---------------------------------------------------------------- the side panel
function line(text, cls = "meta") { const s = document.createElement("span"); s.className = cls; s.textContent = text; return s; }
function button(text, onclick, title = "") { const b = document.createElement("button"); b.textContent = text; b.onclick = onclick; if (title) b.title = title; return b; }

// Press and move: drag the preset file out (onto the synth's window). Press and release: `onClick`.
// As on the step 4a page, which worked in FL: no pointer capture, so that WebKit leaves the
// mouse to the native drag session.
function draggable(el, which, onClick, onDouble) {
  let press = null;
  const idOf = () => typeof which === "function" ? which() : which;
  el.addEventListener("pointerdown", e => { if (e.button === 0) press = { x: e.clientX, y: e.clientY, sent: false }; });
  el.addEventListener("pointermove", async e => {
    const id = idOf();
    if (!press || press.sent || !(e.buttons & 1) || !byId.has(id) || !takesDrop(byId.get(id)) || Math.hypot(e.clientX - press.x, e.clientY - press.y) < 4) return;
    press.sent = true; el.classList.add("dragging");
    const r = await sidus.startDrag(id);
    if (!r || !r.ok) { flash(`Glisser impossible : ${r ? r.reason : "pas de réponse"}`); el.classList.remove("dragging"); }
  });
  const end = clicked => e => { if (clicked && press && !press.sent && byId.has(idOf())) onClick(e); press = null; el.classList.remove("dragging"); };
  el.addEventListener("pointerup", end(true));
  el.addEventListener("pointercancel", end(false));
  el.addEventListener("pointerleave", end(false));
  if (onDouble) el.addEventListener("dblclick", onDouble);
}

function item(id, onClick, onDouble) {
  const p = byId.get(id), el = document.createElement("div");
  el.className = "item"; el.dataset.id = id; el.title = describe(p);
  el.append(line(p.n, "name"));
  if (fav.has(id)) el.append(line("★", "star"));
  el.append(Object.assign(document.createElement("small"), { textContent: state.synth || synthCount < 2 ? ONE[p.c] : SYNTHS[p.s] }));  // the synth, when there is a choice
  draggable(el, id, onClick, onDouble);
  el.addEventListener("contextmenu", e => openMenu(e, id));
  return el;
}

function star(p) {
  const b = button(fav.has(p.i) ? "★" : "☆", e => { e.stopPropagation(); toggleFavourite(p.i); }, fav.has(p.i) ? "Retirer des favoris (F)" : "Ajouter aux favoris (F)");
  b.className = `icon star${fav.has(p.i) ? " on" : ""}`; b.setAttribute("aria-pressed", fav.has(p.i));
  b.addEventListener("pointerdown", e => e.stopPropagation());  // not a drag of the card
  return b;
}

function panel() {
  const p = byId.get(state.sel), card = $("#card");
  card.oncontextmenu = null;
  if (!p) {
    card.className = "empty";
    card.replaceChildren(line("Clique sur un point pour écouter un preset. Les sons proches sur la carte se ressemblent."));
    $("#nearBox").hidden = true;
  } else {
    const title = document.createElement("div"), name = document.createElement("h2");
    card.className = takesDrop(p) ? "grab" : "";
    card.title = takesDrop(p) ? `Glisse la fiche sur ${host(p)} pour charger le preset. Clic droit : plus d'options.` : "Clic droit : plus d'options.";
    name.textContent = p.n; name.className = playing === p.i ? "playing" : "";
    title.className = "title"; title.append(name, star(p));
    card.replaceChildren(title, line(describe(p) + (p.au ? ` · ${p.au}` : "")));
    if (p.w) card.append(line(`À vérifier : ${p.w}`, "meta warn"));
    const hint = document.createElement("div"); hint.className = "hint";
    if (takesDrop(p)) hint.append(`Glisse la fiche sur ${host(p)} pour charger le preset.`);
    else {
      const copy = button("Copier le nom", e => { e.stopPropagation(); copyName(p); }, "Pour le retrouver dans les presets de Vital");
      copy.addEventListener("pointerdown", e => e.stopPropagation());
      hint.append(copy, "puis colle-le dans la recherche de Vital.");
    }
    card.append(hint);
    if (!card.dataset.ready) { draggable(card, () => state.sel, () => listen(state.sel)); card.dataset.ready = "1"; }
    card.oncontextmenu = e => openMenu(e, p.i);
    $("#nearBox").hidden = false;
    const near = nearOf(p), filtered = P.some(q => !shown(q));
    $("#nearTitle").textContent = filtered ? "Sons proches, avec les filtres" : "Sons proches";
    $("#near").replaceChildren(...near.map((i, n) => item(i, () => { cursor = n; mark(); listen(i); }, () => select(i))));
    if (!near.length) $("#near").append(line("Aucun de ses 20 plus proches voisins ne passe les filtres."));
  }
  const searching = $("#query").value.trim() !== "";
  $("#foundBox").hidden = !searching;
  if (searching) {
    $("#foundTitle").textContent = !found.length ? "Aucun preset trouvé" : found.length > MAX_FOUND ? `${found.length} résultats, les ${MAX_FOUND} premiers` : `${found.length} résultat${found.length > 1 ? "s" : ""}`;
    $("#found").replaceChildren(...found.slice(0, MAX_FOUND).map((i, n) => item(i, () => { cursor = n; select(i); })));
  }
  mark();
}
// The list that the arrow keys go through: the search results while searching, else the neighbours.
const list = () => $("#query").value.trim() ? found.slice(0, MAX_FOUND) : byId.has(state.sel) ? nearOf(byId.get(state.sel)) : [];
const listBox = () => $("#query").value.trim() ? $("#found") : $("#near");
function mark() {
  document.querySelectorAll(".item").forEach(el => el.classList.toggle("playing", Number(el.dataset.id) === playing));
  [...listBox().children].forEach((el, n) => { el.classList.toggle("cursor", n === cursor); if (n === cursor) el.scrollIntoView({ block: "nearest" }); });
  const title = $("#card h2"); if (title) title.className = playing === state.sel ? "playing" : "";
  $("#card").classList.toggle("playing", playing === state.sel);
}
function move(step) { const l = list(); if (!l.length) return; cursor = Math.max(0, Math.min(l.length - 1, cursor + step)); mark(); listen(l[cursor]); }

// ---------------------------------------------------------------- header: filters, types, volume
function chips() {
  const counts = {}; for (const p of P) counts[p.c] = (counts[p.c] || 0) + 1;
  $("#chips").replaceChildren(...Object.keys(KINDS).filter(c => counts[c]).map(c => {
    const b = document.createElement("button"), dotEl = document.createElement("i"), k = state.colors.indexOf(c);
    b.className = "chip"; if (k >= 0) dotEl.style.background = `var(--s${k + 1})`;
    b.append(dotEl, KINDS[c]);  // the counts are in the type menu
    b.setAttribute("aria-pressed", k >= 0); b.title = `${counts[c]} presets. Clic : colorer ce type sur la carte (3 au plus)`;
    b.onclick = () => { const i = state.colors.indexOf(c); if (i >= 0) state.colors[i] = null; else { const free = state.colors.indexOf(null); state.colors[free < 0 ? 2 : free] = c; } chips(); draw(); save(); };
    return b;
  }));
}
function filters() {
  const synths = {}; for (const p of P) synths[p.s] = (synths[p.s] || 0) + 1;
  const here = [2, 1, 3].filter(s => synths[s]);  // only the synths on the map
  $("#synth").hidden = here.length < 2;  // one synth: nothing to choose
  $("#synth").replaceChildren(...[[0, "Tous"], ...here.map(s => [s, SYNTHS[s]])].map(([s, label]) => {
    const b = button(label, () => { state.synth = s; filters(); refilter(); }, s ? `${synths[s]} presets` : `${P.length} presets`);
    b.setAttribute("aria-pressed", state.synth === s); return b;
  }));
  const kinds = {}; for (const p of P) kinds[p.c] = (kinds[p.c] || 0) + 1;
  $("#kind").replaceChildren(...[["*", "Tous les types"], ...Object.keys(KINDS).filter(c => kinds[c]).map(c => [c, `${KINDS[c]} (${kinds[c]})`])]
    .map(([value, label]) => Object.assign(document.createElement("option"), { value, textContent: label, selected: value === (state.kind ?? "*") })));
  const packs = {}; for (const p of P) packs[p.p] = (packs[p.p] || 0) + 1;
  const options = [["", `Tous les packs (${Object.keys(packs).length})`], ...Object.entries(packs).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([name, n]) => [name, `${name || "sans pack"} (${n})`])];
  $("#pack").replaceChildren(...options.map(([value, label]) => Object.assign(document.createElement("option"), { value, textContent: label, selected: value === state.pack })));
  favButton();
}
function refilter() { found = search($("#query").value); cursor = -1; panel(); draw(); save(); }
$("#pack").onchange = e => { state.pack = e.target.value; refilter(); };
$("#kind").onchange = e => { state.kind = e.target.value === "*" ? null : e.target.value; refilter(); };
$("#favOnly").onclick = () => { state.favOnly = !state.favOnly; favButton(); refilter(); };
$("#query").oninput = () => { found = search($("#query").value); cursor = -1; panel(); draw(); };
function showVolume(db) { $("#volumeText").textContent = `${Number(db) > 0 ? "+" : ""}${Number(db).toFixed(1).replace(".", ",")} dB`; }
$("#volume").oninput = e => { showVolume(e.target.value); sidus.setVolume(Number(e.target.value)); };

// ---------------------------------------------------------------- the map's mouse
canvas.addEventListener("wheel", e => { e.preventDefault(); const b = canvas.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .002)), e.clientX - b.left, e.clientY - b.top); }, { passive: false });
canvas.onpointerdown = e => { if (e.button !== 0) return; drag = { x: e.clientX, y: e.clientY, cx: state.view.cx, cy: state.view.cy, moved: false }; canvas.setPointerCapture(e.pointerId); };
canvas.onpointermove = e => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (state.view.k > 1 && (drag.moved ||= Math.hypot(dx, dy) > 4)) { const { s } = frame(); state.view.cx = drag.cx - dx / s; state.view.cy = drag.cy + dy / s; tip.style.display = "none"; draw(); }
    return;
  }
  const id = nearest(e); tip.style.display = id ? "block" : "none";
  if (!id) { hoverId = 0; return; }
  const p = byId.get(id), [x, y] = frame().at(p);
  tip.textContent = `${fav.has(id) ? "★ " : ""}${p.n} (${kind(p)})`;
  tip.style.left = Math.max(4, Math.min(x + 12, canvas.clientWidth - tip.offsetWidth - 4)) + "px"; tip.style.top = Math.max(4, y - 30) + "px";
  if (e.shiftKey && id !== hoverId) listen(id);  // Shift + hover: hear without selecting
  hoverId = id;
};
canvas.onpointerup = e => { const still = drag && !drag.moved; if (drag && drag.moved) save(); drag = null; if (still) { const id = nearest(e); if (id) select(id); } };
canvas.onpointercancel = () => { drag = null; };
canvas.addEventListener("contextmenu", e => { const id = nearest(e); if (id) { select(id, { play: false }); openMenu(e, id); } else e.preventDefault(); });
canvas.onpointerleave = () => { tip.style.display = "none"; hoverId = 0; };
$("#in").onclick = () => zoom(1.6); $("#out").onclick = () => zoom(1 / 1.6); $("#reset").onclick = () => zoom(1e-9);
function miniGo(e) { if (!(e.buttons & 1)) return; const b = mini.getBoundingClientRect(), size = mini.clientWidth, s = (size - 8) / Math.max(box.w, box.h); state.view.cx = box.x + (e.clientX - b.left - size / 2) / s; state.view.cy = box.y - (e.clientY - b.top - size / 2) / s; draw(); }
mini.onpointerdown = e => { mini.setPointerCapture(e.pointerId); miniGo(e); };
mini.onpointermove = miniGo;
mini.onpointerup = () => save();

// ---------------------------------------------------------------- keyboard
document.addEventListener("keydown", e => {
  const typing = e.target === $("#query");
  if (!$("#menu").hidden) { menuKey(e); return; }
  if (!$("#sheet").hidden) { if (e.key === "Escape") closeSheet(); return; }
  if (e.key === "Escape") { if ($("#query").value) { $("#query").value = ""; found = []; cursor = -1; panel(); draw(); } else e.target.blur?.(); return; }
  if (typing && !["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) return;
  if (!typing && e.target.matches?.("input, select")) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const l = list();
  const actions = {
    ArrowDown: () => move(1), ArrowUp: () => move(-1),
    Enter: () => { if (cursor >= 0) select(l[cursor]); else if (l.length) select(l[0]); },
    ArrowRight: () => { if (cursor >= 0) select(l[cursor]); },
    ArrowLeft: back,
    f: () => toggleFavourite(cursor >= 0 ? l[cursor] : state.sel), F: () => toggleFavourite(cursor >= 0 ? l[cursor] : state.sel),  // the one being heard
    "/": () => $("#query").focus(),
    "?": help,
    " ": () => { if (playing) sidus.stop(); else listen(cursor >= 0 ? l[cursor] : state.sel); },
  };
  if (actions[e.key]) { e.preventDefault(); actions[e.key](); }
});

// ---------------------------------------------------------------- saved with the FL project
let saving = 0;
function save() { clearTimeout(saving); saving = setTimeout(() => sidus.saveUiState(JSON.stringify({ v: 1, ...state, history: history.slice(-20) })), 400); }
function restore(text) {
  let s; try { s = JSON.parse(text); } catch { return; }
  if (!s || s.v !== 1) return;
  if (Array.isArray(s.colors) && s.colors.length === 3) state.colors = s.colors.map(c => c in KINDS ? c : null);
  if (s.synth === 0 || P.some(p => p.s === s.synth)) state.synth = s.synth;
  if (typeof s.pack === "string" && P.some(p => p.p === s.pack)) state.pack = s.pack;
  if (typeof s.kind === "string" && P.some(p => p.c === s.kind)) state.kind = s.kind;
  state.favOnly = s.favOnly === true;
  if (byId.has(s.sel)) state.sel = s.sel;
  if (s.view && s.view.k >= 1 && s.view.k <= MAX_ZOOM && Number.isFinite(s.view.cx) && Number.isFinite(s.view.cy)) state.view = { k: s.view.k, cx: s.view.cx, cy: s.view.cy };
  if (Array.isArray(s.history)) history = s.history.filter(i => byId.has(i));
  state.newOnly = false;  // the new presets of the last refresh: only while this window is open
}

function flash(text, ms = 3500) { const f = $("#flash"); f.textContent = text; f.style.display = "block"; clearTimeout(flash.timer); flash.timer = setTimeout(() => f.style.display = "none", ms); }
async function copyName(p) {
  const name = await sidus.copyName(p.i);
  flash(name ? `« ${name} » copié. Dans Vital, clique sur le nom du preset en haut, puis colle-le (⌘V) dans la recherche.` : "Copie impossible", 8000);
}

// ---------------------------------------------------------------- menus: right click on a preset, and ⋯
function menu(x, y, entries) {
  const m = $("#menu");
  m.replaceChildren(...entries.map(entry => {
    if (!entry) return document.createElement("hr");
    const [text, action, disabled] = entry, b = button(text, () => { closeMenu(); action(); });
    b.setAttribute("role", "menuitem"); b.disabled = !!disabled; return b;
  }));
  m.hidden = false;
  m.style.left = Math.max(4, Math.min(x, innerWidth - m.offsetWidth - 4)) + "px";
  m.style.top = Math.max(4, Math.min(y, innerHeight - m.offsetHeight - 4)) + "px";
  m.querySelector("button:not(:disabled)")?.focus();
  tip.style.display = "none";
}
function closeMenu() { $("#menu").hidden = true; }
function menuKey(e) {
  const items = [...$("#menu").querySelectorAll("button:not(:disabled)")], at = items.indexOf(document.activeElement);
  if (e.key === "Escape") { e.preventDefault(); closeMenu(); }
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); items[(at + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus(); }
  // Enter and Space press the focused button by themselves
}
// No web page menu (Reload…) in a plug-in window: the text fields keep theirs, for pasting.
document.addEventListener("contextmenu", e => { if (!e.target.closest("input")) e.preventDefault(); });
document.addEventListener("pointerdown", e => { if (!$("#menu").hidden && !$("#menu").contains(e.target)) closeMenu(); }, true);
addEventListener("blur", closeMenu);
addEventListener("resize", closeMenu);
$("aside").addEventListener("scroll", closeMenu);

function openMenu(e, id) {
  e.preventDefault(); e.stopPropagation();
  const p = byId.get(id); if (!p) return;
  menu(e.clientX, e.clientY, [
    ["Afficher dans le Finder", () => sidus.reveal(id)],
    ["Copier le nom", () => copyName(p)],
    null,
    [fav.has(id) ? "Retirer des favoris" : "Ajouter aux favoris", () => toggleFavourite(id)],
  ]);
}
let refreshing = false;  // a refresh is running: the map cannot be reorganised meanwhile
$("#more").onclick = () => {
  const b = $("#more").getBoundingClientRect();
  menu(b.right - 220, b.bottom + 4, [["Réorganiser la carte…", reorganise, refreshing], null, ["Aide et raccourcis", help]]);
};

function sheet(title, ...content) {
  const body = $("#sheetBody"), h = document.createElement("h2");
  h.textContent = title; body.replaceChildren(h, ...content);
  $("#sheet").hidden = false;
  body.querySelector(".primary, button")?.focus();
}
function closeSheet() { $("#sheet").hidden = true; }
$("#sheet").onclick = e => { if (e.target === $("#sheet")) closeSheet(); };
const paragraph = text => Object.assign(document.createElement("p"), { textContent: text });
const actions = (...buttons) => { const row = document.createElement("div"); row.className = "row"; row.append(...buttons); return row; };

function reorganise() {
  const go = button("Réorganiser", () => { closeSheet(); startRefresh(true, true); });
  go.className = "primary";
  sheet("Réorganiser la carte",
    paragraph("Les nouveaux presets se placent près des sons qui leur ressemblent, sans bouger les autres. Après de nombreux ajouts, la carte peut être réorganisée."),
    paragraph("Toute la carte est alors recalculée en partant des positions actuelles : la plupart des points bougent à peine, les mal placés trouvent leur vraie place. Environ 10 s, plus le rendu des presets nouveaux."),
    actions(button("Annuler", closeSheet), go));
}

const HELP = [
  ["Clic sur un point", "écouter le preset et voir les sons proches"],
  ["Glisser la fiche", "charger le preset dans Serum"],
  ["Clic droit", "Finder, copier le nom, favori"],
  ["Maj + survol", "écouter au passage"],
  ["Molette, glisser", "zoomer, se déplacer"],
  ["↑ ↓", "parcourir la liste en écoutant"],
  ["Entrée ou →", "passer au preset entendu"],
  ["←", "revenir au précédent"],
  ["Espace", "arrêter ou réécouter"],
  ["F", "favori"],
  ["/", "chercher ; Échap pour effacer"],
];
function help() {
  const list = document.createElement("dl");
  for (const [keys, what] of HELP) list.append(Object.assign(document.createElement("dt"), { textContent: keys }), Object.assign(document.createElement("dd"), { textContent: what }));
  sheet("Aide", list, paragraph("Vital ne prend pas les presets glissés : copie le nom, puis colle-le dans la recherche des presets de Vital."),
    actions(button("Fermer", closeSheet)));
}

// ---------------------------------------------------------------- start
async function poll() {
  const s = await sidus.status();
  if (s.playing !== playing) { playing = s.playing; mark(); draw(); }
  if (document.activeElement !== $("#volume") && Math.abs($("#volume").value - s.volume) > .01) { $("#volume").value = s.volume; showVolume(s.volume); }
}

// ---------------------------------------------------------------- the map file, read again after each refresh
async function loadMap() {
  let map;
  try {
    const response = await fetch(sidus.mapUrl, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    map = await response.json();
  } catch (error) {
    sidus.log(`map not loaded: ${error}`);
    return false;
  }
  P = map.points; byId = new Map(); synthCount = new Set(P.map(p => p.s)).size;
  for (const p of P) { byId.set(p.i, p); p.haystack = plain([p.n, p.p, p.au, KINDS[p.c], ONE[p.c], SYNTHS[p.s], ...p.t].join(" ")); }
  const xs = P.map(p => p.x), ys = P.map(p => p.y), [a, b, c, d] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  box = P.length ? { x: (a + b) / 2, y: (c + d) / 2, w: b - a || 1, h: d - c || 1 } : { x: .5, y: .5, w: 1, h: 1 };
  return true;
}

async function reloadMap(reorganised) {
  if (!await loadMap()) return;
  if (!byId.has(state.sel)) state.sel = 0;
  history = history.filter(i => byId.has(i));
  if (reorganised || state.view.k === 1) state.view = { k: 1, cx: box.x, cy: box.y };  // every point moved
  found = search($("#query").value); cursor = -1;
  chips(); filters(); panel(); draw(); save();
}

// ---------------------------------------------------------------- refresh: sidus.refresh, run by the plug-in
const STEPS = { index: "Recherche des presets nouveaux ou modifiés…", render: "Rendu", analyze: "Analyse des sons…", map: "Mise à jour de la carte…" };
let seenFinished, renderClock = null, later = false;  // later: the user put off a long refresh
const plural = (n, one, many) => `${n.toLocaleString("fr")} ${n > 1 ? many : one}`;
const minutes = s => s < 90 ? `${Math.max(1, Math.round(s / 10) * 10)} s` : `${Math.round(s / 60)} min`;
const when = iso => iso ? new Date(iso).toLocaleString("fr", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";

const firstMap = s => !s.reorganise && s.on_map > 0 && (s.added || []).length === s.on_map;  // every preset is new

function showRefresh(s) {
  const state_ = s.state === "running" && !s.running ? "interrupted" : s.state || "";
  const text = $("#refreshText"), bar = $("#refreshBar");
  const show = (el, on) => { el.hidden = !on; };
  text.className = ""; text.title = "";
  const asking = state_ === "confirm" && !later;
  show(bar, s.running); show($("#refreshStop"), s.running); show($("#refreshGo"), !s.running && !asking);
  show($("#refreshYes"), asking); show($("#refreshLater"), asking);
  refreshing = !!s.running;
  if (s.running) {
    const step = STEPS[s.step] || "Préparation…";
    if (s.step === "render" && s.total) {
      bar.max = s.total; bar.value = s.done || 0;
      if (!renderClock || renderClock.total !== s.total) renderClock = { start: Date.now(), done: s.done || 0, total: s.total };
      const rate = (Date.now() - renderClock.start) / 1000 / Math.max(1, (s.done || 0) - renderClock.done);
      const left = (s.done || 0) > renderClock.done ? `, encore ${minutes(rate * (s.total - s.done))}` : "";
      text.textContent = `${s.reorganise ? "Réorganisation : " : ""}${step} ${s.done || 0} sur ${plural(s.total, "preset", "presets")}${left}`;
    } else {
      bar.removeAttribute("value");  // moving without a measure
      text.textContent = (s.reorganise ? "Réorganisation : " : "") + step;
    }
    return;
  }
  renderClock = null;
  if (state_ === "confirm") {
    text.textContent = later ? "" : `${plural(s.to_render, "preset", "presets")} à rendre, environ ${minutes(s.estimate_s)}. Lancer maintenant ?`;
  } else if (state_ === "done") {
    const news = (s.added || []).length, gone = s.found ? s.found.missing : 0, failed = s.rendered ? s.rendered.failed : 0;
    // Said only when there is something to say: the map's size is already in its corner.
    const parts = s.reorganise ? ["Carte réorganisée"] : news && !firstMap(s) ? [`${plural(news, "nouveau preset", "nouveaux presets")} sur la carte`] : [];
    if (gone) parts.push(`${plural(gone, "retiré", "retirés")} (fichier disparu)`);
    if (failed) parts.push(`${plural(failed, "en échec", "en échec")} au rendu`);
    text.textContent = parts.join(", ");
    $("#refreshGo").title = `Rafraîchir : ajoute à la carte les presets nouveaux ou modifiés. Dernier rafraîchissement : ${when(s.finished)}`;
  } else if (state_ === "failed") {
    text.textContent = "Le rafraîchissement a échoué."; text.className = "bad";
    text.title = `${s.message || ""}\nDétails : data/logs/refresh.log`;
  } else if (state_ === "stopped" || state_ === "interrupted") {
    text.textContent = state_ === "stopped" ? "Rafraîchissement arrêté : relance-le pour reprendre." : "Rafraîchissement interrompu : relance-le pour reprendre.";
  } else {
    text.textContent = "";
  }
  const news = state_ === "done" && !firstMap(s) ? (s.added || []) : [];
  added = new Set(news);
  if (!news.length && state.newOnly) { state.newOnly = false; refilter(); }
  show($("#newOnly"), news.length > 0);
  $("#newOnly").textContent = `Nouveaux (${news.length})`; $("#newOnly").setAttribute("aria-pressed", state.newOnly);
}

async function pollRefresh() {
  const s = await sidus.refreshStatus();
  if (!s) return;
  const finished = s.state === "done" && !s.running ? s.finished : null;
  if (seenFinished === undefined) seenFinished = finished || "";  // what the window opened with
  if (finished && finished !== seenFinished) {
    showRefresh(s); await reloadMap(s.reorganise);
    if ((s.added || []).length && !s.reorganise) flash(`${plural(s.added.length, "nouveau preset", "nouveaux presets")} : bouton « Nouveaux » pour ne voir qu'eux.`);
  }
  if (finished) seenFinished = finished;
  showRefresh(s);
}

async function startRefresh(reorganise, confirmed) {
  const r = await sidus.refresh(reorganise, confirmed);
  if (!r || !r.ok) flash(r && /already/.test(r.reason) ? "Un rafraîchissement est déjà en cours." : `Impossible de lancer le rafraîchissement : ${r ? r.reason : "pas de réponse"}`);
  later = false;
  pollRefresh();
}
$("#refreshGo").onclick = () => startRefresh(false, false);
$("#refreshYes").onclick = () => startRefresh(false, true);
$("#refreshLater").onclick = () => { later = true; pollRefresh(); };
$("#refreshStop").onclick = async () => { await sidus.stopRefresh(); pollRefresh(); };
$("#newOnly").onclick = () => { state.newOnly = !state.newOnly; $("#newOnly").setAttribute("aria-pressed", state.newOnly); refilter(); };

// ---------------------------------------------------------------- first launch: no map yet
const STARTING_MS = 30000;  // a first launch that has not shown up by then has failed to start
const WELCOME_STEPS = [
  ["python", "Installation de Python et des bibliothèques"], ["model", "Téléchargement du modèle d'écoute (780 Mo)"],
  ["index", "Recherche des presets"], ["render", "Écoute des presets"], ["analyze", "Comparaison des sons"], ["map", "Dessin de la carte"],
];
const gb = bytes => `${(bytes / 1e9).toLocaleString("fr", { maximumFractionDigits: 1 })} Go`;
const mb = bytes => `${Math.round(bytes / 1e6).toLocaleString("fr")} Mo`;

function check(id, cls, text, detail = "", action = null) {
  const li = $(id), mark = document.createElement("span"), label = document.createElement("span");
  mark.className = cls; label.textContent = text;  // the mark is drawn by ::before
  li.replaceChildren(mark, label, action || document.createElement("span"));
  if (detail) { const small = document.createElement("small"); small.textContent = detail; li.append(small); }
}

function welcome(found) {
  return new Promise(resolve => {
    const installed = found.edition === "installed";
    let setup = found, chosen = "", clock = null;
    // When « Construire la carte » was clicked. The job only shows as running once its Python has
    // started and taken the lock, a few seconds later: until then the button stays off, or three
    // impatient clicks start three jobs (2026-12-12).
    let starting = 0;
    const steps = WELCOME_STEPS.filter(([step]) => installed || (step !== "python" && step !== "model"));
    $("#welcome").hidden = false;
    $("#welcomeIntro").textContent = installed
      ? "La première fois, Sidus installe ce qu'il lui faut (environ 1,1 Go à télécharger), puis écoute toute ta bibliothèque. Tu peux continuer à travailler, ou même fermer cette fenêtre : le travail continue, et rien n'est perdu si tu l'arrêtes."
      : "Édition de développement : la carte se construit avec le .venv et le config.toml du projet.";

    function showChecks() {
      // One synth is enough: Serum 2 with its presets, or Vital with its own.
      const serum = !!(setup.serum2 || !installed) && setup.presetCount > 0, vital = !!setup.vitalPresets && setup.vitalCount > 0;
      const count = (serum ? setup.presetCount + setup.serum1Count : 0) + (vital ? setup.vitalCount : 0), space = setup.freeBytes >= setup.neededBytes;
      const none = !serum && !vital;
      check("#checkSerum2", setup.serum2 ? "ok" : none ? "no" : "maybe", setup.serum2 ? "Serum 2 est installé" : "Serum 2 n'est pas installé",
            setup.serum2 || (none ? "Attendu dans /Library/Audio/Plug-Ins/VST3/Serum2.vst3" : "Facultatif : la carte montrera Vital."));
      $("#checkPresets").hidden = $("#checkSerum1").hidden = !setup.serum2 && installed;
      check("#checkPresets", setup.presetCount ? "ok" : vital ? "maybe" : "no",
            setup.presetCount ? `${plural(setup.presetCount, "preset Serum 2", "presets Serum 2")}` : setup.presets ? "Aucun preset dans ce dossier" : "Dossier des presets introuvable",
            setup.presets || "Choisis le dossier où sont tes presets Serum 2.",
            installed ? button("Changer…", async () => {
              const path = await sidus.chooseFolder(setup.presets || "");
              if (path) { chosen = path; setup = await sidus.setupStatus(path); showChecks(); }
            }, "Choisir un autre dossier de presets") : null);
      check("#checkSerum1", setup.serum1 ? "ok" : "maybe",
            setup.serum1 ? `Serum 1 est installé : ${plural(setup.serum1Count, "preset", "presets")} de Serum 1 en plus` : "Serum 1 n'est pas installé (facultatif)",
            setup.serum1 ? setup.serum1Presets : "Les vieux presets .fxp de ta bibliothèque seront laissés de côté.");
      check("#checkVital", vital ? "ok" : none ? "no" : "maybe",
            vital ? `Vital est installé : ${plural(setup.vitalCount, "preset Vital", "presets Vital")}`
              : setup.vital ? "Vital est installé, mais pas ses presets" : "Vital n'est pas installé",
            setup.vitalPresets || (setup.vital ? "Attendus dans ~/Music/Vital, ou là où Vital les range." : none ? "Gratuit sur vital.audio." : "Facultatif : la carte montrera Serum."));
      check("#checkSpace", space ? "ok" : "no", `${gb(setup.freeBytes)} libres sur le disque`, `${gb(setup.neededBytes)} nécessaires, dans ${setup.home}`);
      const ready = !none && space;
      $("#welcomeGo").disabled = !ready;
      return { ready, count, none };
    }

    function showSteps(s) {
      const at = steps.findIndex(([step]) => step === s.step);
      $("#steps").replaceChildren(...steps.map(([step, text], i) => {
        const li = document.createElement("li"), mark = document.createElement("span"), label = document.createElement("span");
        mark.className = i < at ? "ok" : i === at ? "now" : "todo"; label.textContent = text;
        if (i > at) li.className = "later";
        li.append(mark, label, document.createElement("span"));
        return li;
      }));
      const bar = $("#welcomeBar");
      if (s.step === "python" && s.total) { bar.max = s.total; bar.value = s.done || 0; return `${s.done || 0} bibliothèques sur ${s.total}`; }
      if (s.step === "model" && s.total) { bar.max = s.total; bar.value = s.done || 0; return `${mb(s.done || 0)} sur ${mb(s.total)}`; }
      if (s.step === "render" && s.total) {
        bar.max = s.total; bar.value = s.done || 0;
        if (!clock || clock.total !== s.total) clock = { start: Date.now(), done: s.done || 0, total: s.total };
        const rate = (Date.now() - clock.start) / 1000 / Math.max(1, (s.done || 0) - clock.done);
        const left = (s.done || 0) > clock.done + 3 ? `, encore ${minutes(rate * (s.total - s.done))} environ` : "";
        return `${s.done || 0} sur ${plural(s.total, "preset", "presets")}${left}`;
      }
      bar.removeAttribute("value");
      return "";
    }

    async function follow() {
      const s = await sidus.refreshStatus();
      if (!s) return;
      const interrupted = s.state === "running" && !s.running;
      $("#welcomeStop").hidden = !s.running; $("#welcomeGo").hidden = s.running;
      $("#steps").hidden = !s.running;  // a job that ended no longer says where it was
      $("#checks").hidden = s.running;
      $("#welcomeBar").hidden = !s.running;
      const text = $("#welcomeText"); text.className = "";
      if (s.running) {
        starting = 0;
        text.textContent = showSteps(s);
        return;
      }
      const ended = s.finished && Date.parse(s.finished) >= starting - 2000;  // this start already failed or stopped
      if (starting && Date.now() - starting < STARTING_MS && !ended) {
        $("#welcomeGo").disabled = true;
        text.textContent = "Démarrage…";
        return;
      }
      starting = 0;
      clock = null;
      if (s.state === "done") {
        setup = await sidus.setupStatus(chosen);
        if (setup.ready) { $("#welcome").hidden = true; clearInterval(timer); resolve(); return; }
      }
      const { count, none } = showChecks();
      if (s.state === "stopped" || interrupted) {
        text.textContent = `${s.state === "stopped" ? "Arrêté" : "Interrompu"}. Ce qui est fait est gardé : reprends quand tu veux.`;
        $("#welcomeGo").textContent = "Reprendre";
      } else if (s.state === "failed") {
        text.className = "bad";
        text.textContent = `Un problème est survenu : ${s.message || "erreur inconnue"}. Le détail est dans ${setup.home}/data/logs/refresh.log.`;
        $("#welcomeGo").textContent = "Réessayer";
      } else {
        text.textContent = none ? "Installe Serum 2 ou Vital, puis rouvre cette fenêtre : Sidus a besoin de l'un des deux."
          : count ? `Écouter ${plural(count, "preset", "presets")} prend environ ${minutes(count * 0.35 + 60)} sur un Mac récent${installed ? ", plus le téléchargement" : ""}.` : "";
        $("#welcomeGo").textContent = "Construire la carte";
      }
    }

    $("#welcomeGo").onclick = async () => {
      $("#welcomeGo").disabled = true;
      const r = await sidus.setup(chosen || setup.presets);
      if (r && r.ok) starting = Date.now();
      if (!r || !r.ok) { $("#welcomeText").className = "bad"; $("#welcomeText").textContent = `Impossible de commencer : ${r ? r.reason : "pas de réponse"}`; $("#welcomeGo").disabled = false; return; }
      follow();
    };
    $("#welcomeStop").onclick = async () => { await sidus.stopRefresh(); follow(); };
    showChecks();
    const timer = setInterval(follow, 1000);
    follow();
  });
}

async function start() {
  const found = await sidus.setupStatus();
  if (found && !found.ready) await welcome(found);
  pollRefresh();
  setInterval(pollRefresh, 1000);
  await loadMap();
  state.view = { k: 1, cx: box.x, cy: box.y };
  const [saved, favourites, status] = await Promise.all([sidus.loadUiState(), sidus.favourites(), sidus.status()]);
  fav = new Set(favourites || []);
  restore(saved);
  $("#volume").value = status.volume; showVolume(status.volume);
  chips(); filters(); panel();
  new ResizeObserver(() => draw()).observe($("#plot"));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => draw());
  draw();
  setInterval(poll, 300);
}

start();
