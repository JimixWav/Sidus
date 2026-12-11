// Calls the native functions of the plug-in, registered in plugin/src/PluginEditor.cpp.
// Same messages as JUCE's own webview-interop script ("__juce__invoke", answered by
// "__juce__complete"), rewritten here to keep the page free of build steps.
// Outside the plug-in (a browser), `nebula.inPlugin` is false and calls get placeholder answers.
"use strict";

const nebula = (() => {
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

  // What a browser gets instead of the plug-in: enough to lay out and try the page.
  const placeholders = {
    status: () => ({ sampleRate: 0, blocks: 0, playing: 0, volume: 0 }),
    preset: ([id]) => ({ id, name: `preset ${id}`, plugin: "serum2", path: "", hasRender: false }),
    play: () => false,
    setVolume: ([db]) => db,
    startDrag: () => ({ ok: false, reason: "not in the plug-in" }),
    reveal: () => false,
    loadUiState: () => "",
  };

  function call(name, ...params) {
    if (!inPlugin) return Promise.resolve(placeholders[name] ? placeholders[name](params) : null);
    return new Promise(resolve => {
      const id = next++;
      waiting.set(id, resolve);
      juce.backend.emitEvent("__juce__invoke", { name, params, resultId: id });
    });
  }

  const api = { inPlugin, call };
  for (const name of ["status", "preset", "play", "stop", "setVolume", "startDrag", "reveal", "log", "loadUiState", "saveUiState"])
    api[name] = (...params) => call(name, ...params);

  // Errors of the page end up in data/logs/plugin.log, the only place to read them in FL.
  addEventListener("error", e => api.log(`error: ${e.message} (${e.filename}:${e.lineno})`));
  addEventListener("unhandledrejection", e => api.log(`unhandled rejection: ${e.reason}`));
  return api;
})();
