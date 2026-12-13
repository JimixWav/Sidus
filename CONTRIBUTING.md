# Contributing to Sidus

Thank you for helping. Sidus is a small community project: every test report, idea and patch
counts. You can write in English or in French.

## Report a problem or share an idea

Open an issue. The **Test report** and **Problem** templates ask for what helps; otherwise, give:

- your Mac (chip, macOS version), your DAW and its version, Sidus' version;
- what you did, what you expected, what happened;
- the logs: `~/Library/Application Support/Sidus/data/logs/plugin.log` and `refresh.log`
  (the development edition writes them to `data/logs/` in the project).

## Set up the project

See "Build from source" in [README.md](README.md). Then:

- Python tests: `.venv/bin/python -m pytest` (tests marked `plugin` load the real Serum 2 and
  are skipped when it is not installed);
- plug-in tests: `.venv/bin/python scripts/plugin.py build` then `scripts/plugin.py test`;
- the page alone, in a browser: serve `plugin/ui/` and open `index.html` (`?first` plays the
  first launch in slow motion); the plug-in's functions are replaced by stand-ins
  (`plugin/ui/bridge.js`).

Run the tests before each commit.

## Rules of the project

These keep users' libraries safe and the repository free of licensed content.

1. **Preset and plug-in folders are read only.** Nothing may write, rename or move anything in
   them. Renders run in a `sandbox-exec` profile that forbids it (`[safety]` in `config.toml`).
   Everything Sidus makes goes to its own data folder.
2. **No licensed content in the repository**: no presets, renders, embeddings, models or
   databases. `data/` is ignored by git; keep it that way.
3. **Third-party code**: check its licence before reusing anything. Code under a licence that is
   not compatible with the AGPL-3.0 can inspire you, but is rewritten, never copied. Credit the
   source in `THIRD_PARTY.md` and `NOTES.md`.
4. **Each render runs in a subprocess with a timeout**: a preset that crashes or hangs is marked
   as failed and the batch goes on. Long jobs must be able to resume where they stopped.
5. **Findings go to `NOTES.md`**: anything learned about a file format (Serum 2, Vital, FL Studio)
   is written down with the date and the proof (command, bytes seen, result).
6. **Free for everyone**: Sidus depends on nothing that costs money or has a licence that is not
   free.

## Code style

- Code, names and comments in English. The interface is in French for now; translations are
  welcome.
- Python 3.12, standard library first. `src/sidus/setup.py` and `src/sidus/progress.py` must run
  on the standard library alone (they run before the libraries are installed).
- C++17 with JUCE, in the style of the existing files (JUCE's own conventions).
- Small, focused commits with a message that says why.

## Licence of contributions

By contributing, you agree that your work is published under the project's licence, the
GNU Affero General Public License v3.0 or later.
