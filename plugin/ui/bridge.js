// Calls the native functions of the plug-in, registered in plugin/src/PluginEditor.cpp.
// Same messages as JUCE's own webview-interop script ("__juce__invoke", answered by
// "__juce__complete"), rewritten here to keep the page free of build steps.
// Outside the plug-in (a browser on data/reports/plugin-ui/), `sidus.inPlugin` is false: the
// map comes through the reports server and sounds play in the browser, to try the page.
// With `?first` in the address, the page starts with the first launch, played in slow motion;
// `?lang=en` or `?lang=fr` plays FL Studio's language (else the browser's).
"use strict";

const sidus = (() => {
  const juce = window.__JUCE__;
  const inPlugin = Boolean(juce && juce.backend && juce.initialisationData && juce.initialisationData.__juce__functions);
  const waiting = new Map();
  let next = 0;

  if (inPlugin)
    juce.backend.addEventListener("__juce__complete", ({ promiseId, result }) => {
      const resolve = waiting.get(promiseId);
      if (resolve) {
        waiting.delete(promiseId);
        resolve(result);
      }
    });

  // What a browser gets instead of the plug-in.
  const audio = inPlugin ? null : new Audio();
  const favourites = new Set();
  let volume = 0, saved = "";
  // A refresh in slow motion, to try the page: index, 20 renders, analysis, map.
  let fake = { state: "done", running: false, added: [], finished: "2026-12-12T00:00:00", on_map: 0 };
  function pretend(reorganise, confirmed) {
    if (!confirmed && !reorganise) { fake = { state: "confirm", running: false, to_render: 1900, estimate_s: 700 }; return; }
    // `?update`: the first refresh after an update of Sidus, which installs its libraries again first.
    const update = new URLSearchParams(location.search).has("update") ? Array.from({ length: 15 }, (_, i) => ["python", i * 4, 56]) : [];
    const steps = [...update, ["index", 0, 0], ...Array.from({ length: 21 }, (_, i) => ["render", i, 20]), ["analyze", 0, 0], ["map", 0, 0]];
    fake = { state: "running", running: true, started: new Date().toISOString(), reorganise, step: update.length ? "python" : "index" };
    steps.forEach(([step, done, total], i) => setTimeout(() => { if (fake.running) Object.assign(fake, { step, done, total }); }, 250 * i));
    // `?nothing`: a refresh that finds nothing new.
    const nothing = new URLSearchParams(location.search).has("nothing");
    setTimeout(() => { if (fake.running) fake = { state: "done", running: false, reorganise, added: reorganise || nothing ? [] : [1, 2, 3], found: nothing ? { new: 0, updated: 0, missing: 0 } : { new: 3, updated: 0, missing: 1 }, rendered: { ok: 3, flagged: 0, failed: 0 }, finished: new Date().toISOString() }; }, 250 * steps.length);
  }
  // The first launch, for `?first`: Python, model, then a refresh of 20 presets.
  const first = new URLSearchParams(location.search).has("first");
  // `?first&only=vital`, `?first&only=serum`, `?first&only=none`: the welcome of a Mac with one synth, or none.
  const only = new URLSearchParams(location.search).get("only");
  const where = { edition: "installed", ready: !first, home: "/Users/you/Library/Application Support/Sidus", serum2: "/Library/Audio/Plug-Ins/VST3/Serum2.vst3",
                  presets: "/Library/Audio/Presets/Xfer Records/Serum 2 Presets/Presets", presetsExist: true, presetCount: 1660, serum1: "", serum1Presets: "",
                  serum1Count: 0, vital: "/Library/Audio/Plug-Ins/VST3/Vital.vst3", vitalPresets: "/Users/you/Music/Vital", vitalCount: 249,
                  freeBytes: 240e9, neededBytes: 3.8e9 };
  if (only === "vital" || only === "none") Object.assign(where, { serum2: "", presets: "", presetsExist: false, presetCount: 0, serum1Count: 0 });
  if (only === "serum" || only === "none") Object.assign(where, { vital: "", vitalPresets: "", vitalCount: 0 });
  if (first) fake = { };
  function settingUp() {
    const steps = [["python", 0, 56], ["python", 20, 56], ["python", 56, 56], ["model", 0, 780e6], ["model", 300e6, 780e6], ["model", 780e6, 780e6], ["index", 0, 0],
                   ...Array.from({ length: 21 }, (_, i) => ["render", i, 20]), ["analyze", 0, 0], ["map", 0, 0]];
    // As in the plug-in, the job only shows up once its Python has started, 3 s later.
    setTimeout(() => {
      fake = { state: "running", running: true, setup: true, step: "" };
      steps.forEach(([step, done, total], i) => setTimeout(() => { if (fake.running) Object.assign(fake, { step, done, total }); }, 300 * i));
      setTimeout(() => { if (fake.running) { fake = { state: "done", running: false, added: [1, 2], on_map: 2, finished: new Date().toISOString() }; where.ready = true; } }, 300 * steps.length);
    }, STARTUP_MS);
    startups += 1;
  }
  const STARTUP_MS = 3000;
  let startups = 0;  // read by hand in the console: how many jobs the page started
  const placeholders = {
    status: () => ({ sampleRate: 0, blocks: 0, playing: audio && !audio.paused ? Number(audio.dataset.id) : 0, volume }),
    preset: ([id]) => ({ id, name: `preset ${id}`, plugin: "serum2", path: "", hasRender: true }),
    play: ([id]) => { audio.src = `../sounds/${id}.flac`; audio.dataset.id = id; audio.volume = Math.min(1, 10 ** (volume / 20)); audio.play().catch(() => {}); return true; },
    stop: () => { audio.pause(); return null; },
    setVolume: ([db]) => (volume = db),
    startDrag: () => ({ ok: false, reason: "only in the plug-in" }),
    reveal: () => false,
    copyName: () => "preset name",  // the plug-in copies the file name to the clipboard
    favourites: () => [...favourites].sort((a, b) => a - b),
    refreshStatus: () => ({ ...fake }),
    refresh: ([reorganise, confirmed]) => { if (fake.running) return { ok: false, reason: "a refresh is already running" }; pretend(reorganise, confirmed); return { ok: true, reason: "" }; },
    stopRefresh: () => { if (!fake.running) return false; fake = { state: "stopped", running: false, finished: new Date().toISOString() }; return true; },
    setFavourite: ([id, on]) => { on ? favourites.add(id) : favourites.delete(id); return [...favourites].sort((a, b) => a - b); },
    setupStatus: ([chosen]) => chosen ? { ...where, presets: chosen, presetCount: 12 } : { ...where },
    chooseFolder: () => prompt("Serum 2 preset folder", where.presets) || "",
    language: () => new URLSearchParams(location.search).get("lang") || (navigator.language.startsWith("fr") ? "fr" : "en"),
    setup: () => { if (fake.running) return { ok: false, reason: "a refresh is already running" }; settingUp(); window.sidusStartups = startups; return { ok: true, reason: "" }; },
    log: ([text]) => console.log(text),
    loadUiState: () => saved,
    saveUiState: ([text]) => { saved = text; return null; },
  };

  function call(name, ...params) {
    if (!inPlugin) return Promise.resolve(placeholders[name] ? placeholders[name](params) : null);
    return new Promise(resolve => {
      const id = next++;
      waiting.set(id, resolve);
      juce.backend.emitEvent("__juce__invoke", { name, params, resultId: id });
    });
  }

  const api = { inPlugin, call, mapUrl: inPlugin ? "/data/map.json" : "../plugin-data/map.json" };
  for (const name of ["status", "preset", "play", "stop", "setVolume", "startDrag", "copyName", "reveal", "favourites", "setFavourite", "refreshStatus", "refresh", "stopRefresh",
                      "setupStatus", "chooseFolder", "setup", "language", "log", "loadUiState", "saveUiState"])
    api[name] = (...params) => call(name, ...params);

  // Errors of the page end up in data/logs/plugin.log, the only place to read them in FL.
  addEventListener("error", e => api.log(`error: ${e.message} (${e.filename}:${e.lineno})`));
  addEventListener("unhandledrejection", e => api.log(`unhandled rejection: ${e.reason}`));
  return api;
})();
