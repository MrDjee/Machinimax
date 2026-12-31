# Machinimax: guide for Claude (and for humans)

Machinimax makes machinima with the game *The Movies* (Lionhead, 2005) and its expansion *Stunts & Effects*. It reads the
user's own game files, plays the game's scenes in its own 3D view, and exports videos. It can also create new scenes, stars and mods.
The code is 0BSD: anyone may change anything, without asking or giving credit.

The code comments, identifiers and most docs are in French. Keep that style in files you edit, and answer the user in their language.

## Run it
- Archive: `Machinimax.exe` starts `outils\python\pythonw.exe logiciel\atelier.py`. Edit a file, restart the software: no build step.
- With your own Python 3.12: `pip install numpy pillow pefile`, then `python atelier.py`. Without Electron in `..\outils\electron`,
  the window opens in Edge.
- Check: `python atelier.py --test` (starts the server, changes a film, no window).
- `python langues.py fr` (or `en`) lists missing texts. `python jeu.py` shows which game folder is used.
- `set MACHINIMA_JEU=<folder>` runs it on another installation of the game; `set MACHINIMAX_DOCUMENTS=<folder>` uses another
  Documents folder, for tests.
- `python distribution/fabriquer.py --zip` rebuilds the complete folder and archive.

Tests need the game with its expansion: nothing works without `MoviesSE.exe` and `Data\pak`.

## How it is built
A local HTTP server (`vue3d.py`, extended by `atelier.py`) serves plain HTML/JS pages, with no framework. Python reads and computes, the
page draws in WebGL.

| Files | Role |
|---|---|
| `atelier.py`, `atelier.html` | main window: projects, film, actors, objects, mods, dressing room |
| `vue3d.py`, `vue3d.html`, `phares.py` (car headlights) | 3D view: scene state (`/etat`), shaders, cameras, lighting, video export |
| `createur.*`, `scenes_creees.py`, `accessoires_creees.py`, `vehicules_crees.py`, `evenements_crees.py`, `partir_du_jeu.py`, `modeles.py` | Scene Creator |
| `starmaker.html`, `fabrique_star.py`, `stars.py` | StarMaker |
| `montage.html`, `export_video.py`, `voix.py`, `levres.py` | editing, video, voices, lip sync |
| `mods.py`, `gltf_import.py`, `gltf_export.py` | mods, Blender models |
| `analyse_lib.py`, `msh.py`, `anm.py`, `flm.py`, `acteurs.py`, `effets.py`, `meteo.py`, `ambiance.py`, `trl.py` | game formats |
| `jeu.py`, `premier_lancement.*` | game folder and language |
| `vignettes.py`, `vignettes.js` | thumbnails photographed from the user's own game |
| `langues/`, `aide/` | texts and built-in help, French and English |
| `catalogue.py`, `catalogue_animations.py`, `portes_decor.py`, `pieces_decor.py`, `escaliers.py` | tools that produce the `.json` file of the same name |

File formats: see `docs/FORMATS.md`, then the docstring at the top of each module, which is the detailed reference.

## Rules that avoid breaking things
- **The game folder is read-only.** Mods live in `Documents\Machinimax\Mods`. User creations go to `Documents\Machinimax`, caches to
  `%LOCALAPPDATA%\TheMoviesMachinima` (`dossiers.py`, which asks Windows where Documents really is: it may be in OneDrive). Never write in the software's own folder.
- **Never add game files** (textures, models, sounds, screenshots) to the repository; the only exception is the few README
  screenshots of the program in `docs/images`. Produce them on the user's computer instead.
- Every path to the game goes through `jeu.py`: no fixed path, no assumed language.
- Every visible text goes in both `langues/fr.json` and `langues/en.json` (`trad("key")` in pages, `langues.t("key")` in Python). When
  behaviour changes, update `aide/fr.md` and `aide/en.md`.
- Some files use CRLF line endings (`atelier.py`, `createur.html`): keep them.
- `memoire_disque.py` keeps computed results; its key covers the program files, so changing the code never serves stale data.
- To match the game, look for the rule in the game's files or in `MoviesSE.exe` before tuning by eye. Comments say what was read
  ("LU", with the function address, e.g. `FUN_009deb10`), deduced ("DEDUIT") or chosen ("CHOISI"): keep that distinction.
- Apply a decoded rule to every file it concerns, not only to the one that showed the bug.
