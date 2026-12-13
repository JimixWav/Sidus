# Sidus: install and try

Sidus lays out your Serum 2 and Vital presets on one map, by how they sound: sounds that are alike are
neighbours. Click a point to hear it, drag its card onto Serum's window to load it there. Vital takes no
dropped preset: "Copy name", then paste it into the search of its presets. A right click on a preset shows it
in the Finder; the star next to its name makes it a favourite.

Sidus speaks French when FL Studio is in French, and English otherwise (outside FL, it follows the Mac's
language).

## What you need

- A Mac with Apple silicon (M1 or later), on macOS 14 Sonoma or later.
- Serum 2 or Vital, with their presets: either one is enough, and when both are there, the map shows them
  together.
- About 4 GB of free space, and an Internet connection on first launch.
- A DAW that loads VST3 plug-ins (FL Studio, Ableton Live, Cubase, Bitwig, Studio One, Reaper) or Audio Units
  (Logic Pro, GarageBand).

## Install

1. Double-click `Sidus-0.2.1.pkg`.
2. macOS may refuse to open it ("Apple could not verify…"): Sidus is free and has no Apple developer account,
   which costs money. Click **OK**, then open **System Settings** → **Privacy & Security**. At the bottom,
   next to "Sidus-0.2.1.pkg was blocked", click **Open Anyway**, then confirm with your password.
3. Follow the installer. It puts the plug-in in `/Library/Audio/Plug-Ins/` (VST3 and Audio Unit).

## First launch

1. In your DAW, scan for new plug-ins if needed, then add **Sidus** as an instrument (manufacturer: Sidus).
2. Open its window. Sidus checks whether Serum 2 and Vital are installed, finds their presets (**Change…**
   if you keep Serum 2's elsewhere) and checks the disk space.
3. Click **Build the map**. Sidus installs what it needs (1.1 GB to download, 2.2 GB once installed), then
   listens to each of your presets: about ten minutes for 1,500 presets on an M1, plus the download. You can
   keep working, or close the window: the work goes on. If you stop it, it picks up where it left off.
4. The map shows up when it is done. Later, after adding presets or installing a synth, click **⟳** (Refresh),
   top right: only the new ones are heard. Help and shortcuts are in the **⋯** menu.

Sidus never changes your presets: it only reads them.

## Where the files are

- The plug-in: `/Library/Audio/Plug-Ins/VST3/Sidus.vst3` and `/Library/Audio/Plug-Ins/Components/Sidus.component`.
- What it installs for itself: `/Library/Application Support/Sidus/`.
- Your data (Python environment, listening model, renders, map, favourites):
  `~/Library/Application Support/Sidus/`. In the Finder: **Go** menu → **Go to Folder…**, then paste this
  path.

## If something goes wrong

Send these two files, with what you were doing and what you saw:

- `~/Library/Application Support/Sidus/data/logs/plugin.log` (the plug-in);
- `~/Library/Application Support/Sidus/data/logs/refresh.log` (the install and the listening).

## Uninstall

Delete `Sidus.vst3`, `Sidus.component` and the folder `/Library/Application Support/Sidus` (asks for your
password), then `~/Library/Application Support/Sidus` to erase your data.

---

Sidus is free software (AGPL-3.0). Its code is open to all, and anyone can contribute.
