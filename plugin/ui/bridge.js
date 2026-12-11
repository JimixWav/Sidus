// Calls the native functions of the plug-in, registered in plugin/src/PluginEditor.cpp.
// Same messages as JUCE's own webview-interop script ("__juce__invoke", answered by
// "__juce__complete"), rewritten here to keep the page free of build steps.
// Outside the plug-in (a browser on data/reports/plugin-ui/), `sidus.inPlugin` is false: the
// map comes through the reports server and sounds play in the browser, to try the page.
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
  const placeholders = {
    status: () => ({ sampleRate: 0, blocks: 0, playing: audio && !audio.paused ? Number(audio.dataset.id) : 0, volume }),
    preset: ([id]) => ({ id, name: `preset ${id}`, plugin: "serum2", path: "", hasRender: true }),
    play: ([id]) => { audio.src = `../sounds/${id}.flac`; audio.dataset.id = id; audio.volume = Math.min(1, 10 ** (volume / 20)); audio.play().catch(() => {}); return true; },
    stop: () => { audio.pause(); return null; },
    setVolume: ([db]) => (volume = db),
    startDrag: () => ({ ok: false, reason: "seulement dans le plugin" }),
    reveal: () => false,
    favourites: () => [...favourites].sort((a, b) => a - b),
    setFavourite: ([id, on]) => { on ? favourites.add(id) : favourites.delete(id); return [...favourites].sort((a, b) => a - b); },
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
  for (const name of ["status", "preset", "play", "stop", "setVolume", "startDrag", "reveal", "favourites", "setFavourite", "log", "loadUiState", "saveUiState"])
    api[name] = (...params) => call(name, ...params);

  // Errors of the page end up in data/logs/plugin.log, the only place to read them in FL.
  addEventListener("error", e => api.log(`error: ${e.message} (${e.filename}:${e.lineno})`));
  addEventListener("unhandledrejection", e => api.log(`unhandled rejection: ${e.reason}`));
  return api;
})();
