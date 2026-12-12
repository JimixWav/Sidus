# Sidus

A sound map of your Serum 2 presets, inside your DAW.

Sidus listens to every preset of your Serum 2 library and lays them out on a 2D map, where
similar sounds are neighbours. Click a point to hear it, browse its closest neighbours, search,
filter by type or pack, keep favourites, then drag a preset onto Serum's window to load it. When
you add presets, a refresh renders only the new ones and places them next to the sounds they
resemble, without moving the rest of the map.

It is a VST3 and Audio Unit instrument, so it runs where you make music: FL Studio (tested), and
any host that loads VST3 (Ableton Live, Cubase, Bitwig, Studio One, Reaper) or AU (Logic Pro,
GarageBand).

Sidus is free software, made by and for its users. Ideas, tests and code are welcome: see
[CONTRIBUTING.md](CONTRIBUTING.md).

## En bref (français)

Sidus place tes presets Serum 2 sur une carte selon leur son : les sons proches sont voisins. Il s'ouvre
comme un instrument dans ton logiciel (FL Studio, Ableton, Logic…), écoute tes presets au premier lancement,
puis ajoute les nouveaux quand tu rafraîchis. Gratuit, libre (AGPL-3.0) et ouvert aux contributions.
Pour l'installer, lis [packaging/LISEZMOI.md](packaging/LISEZMOI.md).

## Install

Requirements: an Apple silicon Mac with macOS 14 or later, Serum 2, about 4 GB of free space,
and an Internet connection on first launch.

1. Open `Sidus-<version>.pkg`. The installer is not signed with a paid Apple developer account,
   so macOS may block it: open System Settings → Privacy & Security and click **Open Anyway**.
2. Add **Sidus** as an instrument in your DAW and open its window.
3. Click **Build the map** (« Construire la carte »). Sidus downloads its Python libraries and
   listening model (about 1.1 GB to download, 2.2 GB installed), then renders and analyses each preset: about ten minutes for
   1,500 presets on an M1, plus the download. You can keep working or close the window meanwhile.

Sidus only reads your presets; it never writes, moves or renames them. Everything it makes goes
to `~/Library/Application Support/Sidus/`. Windows and Intel Macs are not supported yet.

## How it works

- `src/sidus/` (Python): indexes the preset library, renders each preset headless through
  Serum 2 in an isolated, sandboxed subprocess (DawDreamer), turns each render into an embedding
  with a CLAP audio model, and projects the embeddings to 2D with UMAP. New presets are placed
  among their nearest neighbours without moving the others. `sidus.refresh` runs the whole
  chain; `sidus.setup` installs the Python side on first launch.
- `plugin/` (C++17, JUCE): the plug-in. Its interface is a web page (`plugin/ui/`) inside the
  plug-in window. It plays the renders, lets you drag preset files to Serum, and starts the
  Python chain in the background.
- `PLAN.md` holds the roadmap, `NOTES.md` the findings on file formats and measurements, with
  dates and proof, and `RESEARCH.md` the technical leads.

## Build from source (macOS, Apple silicon)

You need Python 3.12 (native arm64) and Apple's command line tools (`xcode-select --install`);
Xcode itself is not required.

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev,plugin]"
.venv/bin/python scripts/plugin.py juce     # downloads JUCE 9.0.7, checked by its hash
.venv/bin/python scripts/plugin.py build    # "Sidus Dev": VST3 that reads this folder
.venv/bin/python -m pytest
```

The development edition reads `config.toml` and `data/` in the project folder. Set the paths of
`config.toml` to your own Serum 2 install, then build the map with
`.venv/bin/python -m sidus.refresh --yes`.

The installer: `.venv/bin/python scripts/package.py build` writes `dist/Sidus-<version>.pkg`
(release edition, VST3 and AU). `scripts/package.py lock` and `scripts/package.py model` pin the
Python libraries and the model to what the project's `.venv` and `data/models/` hold.

## Licence

GNU Affero General Public License v3.0 or later: see [LICENSE](LICENSE). Credits and the
licences of the libraries and model Sidus uses are in [THIRD_PARTY.md](THIRD_PARTY.md).

Serum and Serum 2 are products of Xfer Records. Sidus is not affiliated with Xfer Records.
