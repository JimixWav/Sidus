# Credits and third-party licences

Sidus is free software under the GNU Affero General Public License, version 3 or later
(see `LICENSE`). It is built on the work below. None of it is copied into this repository:
each piece is downloaded, at a pinned version checked by its hash, by the scripts named here.

## Inside the plug-in

| What | Licence | How it gets here |
|---|---|---|
| [JUCE](https://juce.com) 9.0.7, the plug-in framework | AGPLv3 (also offered under a commercial licence, not used here) | `scripts/plugin.py juce` |
| Steinberg VST3 SDK, through JUCE | MIT | with JUCE |
| SQLite, through macOS | public domain | system library |

## Python side (installed on first launch)

| What | Licence | How it gets here |
|---|---|---|
| CPython 3.12.16, standalone build by [python-build-standalone](https://github.com/astral-sh/python-build-standalone) | PSF licence, plus the licences of the libraries it bundles (OpenSSL: Apache 2.0, and others listed in the archive) | in the `.pkg`, from `scripts/package.py` |
| [DawDreamer](https://github.com/DBraun/DawDreamer) 0.9.0, hosts Serum to render presets | GPL-3.0 | `packaging/requirements.lock` |
| PyTorch, Transformers, NumPy, SciPy, scikit-learn, umap-learn and their dependencies (56 libraries in all) | each its own (BSD, MIT, Apache 2.0…) | `packaging/requirements.lock` |
| [CLAP model](https://huggingface.co/laion/larger_clap_music_and_speech) `laion/larger_clap_music_and_speech`, revision `195c3a3e`, by LAION | Apache 2.0 | `packaging/model.json` |

## Ideas and formats learned from others

| Source | Licence | Use |
|---|---|---|
| [serum2vital](https://github.com/btesser/serum2vital) | GPL-3.0 | how a Serum 2 preset splits between the processor and the controller; rewritten |
| [libebur128](https://github.com/jiixyj/libebur128) | MIT | constants of the loudness filters (ITU-R BS.1770); rewritten |
| serum-preset-packager | no licence found | read only, nothing taken |

The details, with dates and proof, are in `NOTES.md`.

## Not included

Serum and Serum 2 belong to Xfer Records; their presets belong to their authors. Sidus never
ships or writes any of them: it reads the presets installed on your Mac, and keeps what it
makes from them (renders, analysis, the map) in your own `~/Library/Application Support/Sidus`.
