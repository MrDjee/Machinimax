# Machinimax

**[🇫🇷 Lire cette page en français](README.fr.md)** · **[💬 Join the Discord server](https://discord.gg/pxdnawV7Ps)**

Machinimax is a free Windows program for making machinima with the sets, actors and animations of *The Movies* (Lionhead, 2005).
It reads the files of your own game and gives you a modern studio around them: a real-time 3D view, free cameras, lighting,
an editing suite and video export up to 4K.

![The workshop: a set, a scene and its actors](docs/images/en-workshop.jpg)

> **You need the game.** Machinimax contains no file from *The Movies*. The game **and** its *Stunts & Effects* expansion must be
> installed on your computer. You never have to run the game: Machinimax only reads its files and never changes them.

## Download

1. Go to the [**latest release**](../../releases/latest) and download `Machinimax.zip` (about 330 MB).
2. Right-click the file, then **Extract All**. Do not run the program from inside the zip.
3. Open the extracted folder and start **`Machinimax.exe`**.
4. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**. This message appears because the program
   has no paid signature.
5. The first start can take about 15 seconds with nothing on screen. Machinimax then looks for your game, or asks for its folder.

There is nothing else to install. To remove Machinimax, delete its folder and `%LOCALAPPDATA%\TheMoviesMachinima`. Your films
stay in `Documents\Machinimax`.

**Requirements:** Windows 10 or 11 (64-bit), 2 GB of free disk space, *The Movies* with *Stunts & Effects*.

## What you can do

- **Shoot scenes.** Choose a set and one of its scenes, cast your actors, change their outfit, hair and make-up, add props.
- **Direct the camera.** Make your own shots with moves, focus, handheld effect and framing guides, or keep the game's camera.
- **Light the scene.** Weather, spotlights, working flashlights and car headlights, shadows, colour grading, saved presets.
- **Create your own scenes** in the Scene Creator, from thousands of game animations, with paths, animals, vehicles, effects and sounds.
- **Create your own stars** with the built-in StarMaker.
- **Edit.** Cut and reorder shots, add transitions, sounds and voices. The lips follow your recordings.
- **Export** an MP4 video, from 1080p to 4K, at 30 or 60 frames per second.
- **Add your own models** (glTF or OBJ, made in Blender for example): props, sets, outfits, hair, animals.

| Scene Creator | Editing suite | StarMaker |
|---|---|---|
| ![Scene Creator](docs/images/en-scene-creator.jpg) | ![Editing suite](docs/images/en-editing.jpg) | ![StarMaker](docs/images/en-starmaker.jpg) |

The program and its help are in English and French. Press **F1** at any time, or follow the guided tour on the first start.
Names of sets and scenes come from your game, in its own language.

## Something wrong?

Look at the "Something wrong?" page of the built-in help first. If that is not enough, ask on the [Discord server](https://discord.gg/pxdnawV7Ps) or open an [issue](../../issues) and say what you
did, what happened, and which version you downloaded. Adding these two files helps a lot. Paste this into the address bar of the
File Explorer to find them:

```
%LOCALAPPDATA%\TheMoviesMachinima\journal
```

They can contain folder names from your computer, such as your Windows user name: read them before sharing.

This is a hobby project, shared as it is, with no promise of support or updates.

## Change it, share it

The code is under the [0BSD licence](LICENSE): use it, change it, share it, sell it, without asking and without giving credit.
It is readable as it is, in the `logiciel` folder of the download. Edit a file, restart Machinimax, and the change is there.

- [`CLAUDE.md`](CLAUDE.md) explains how the program is built. AI assistants such as Claude Code can use it too: open the `logiciel` folder and ask
  for the change you want.
- [`docs/FORMATS.md`](docs/FORMATS.md) describes the game's file formats.
- The bundled tools (Python, Electron, FFmpeg, Rhubarb...) keep their own licences: see [`THIRD_PARTY.md`](THIRD_PARTY.md).

This repository holds only the code. To run it, the simplest way is to download the release and replace its `logiciel` folder with these files.

## Legal

*The Movies* and *Stunts & Effects* belong to their respective owners. Machinimax is an unofficial fan project, neither affiliated with
nor endorsed by them.
