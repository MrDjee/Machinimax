# The Movies: file formats

What reverse engineering has established so far. Each module's docstring gives byte offsets and says what is certain. `FUN_...` addresses
refer to `MoviesSE.exe`, which is the same program in the French and English versions compared.

## Conventions
- Metres, Z up. Text is Latin-1; film titles and star names are UTF-16.
- The game runs scenes in 0.1 s ticks. The game camera's field of view is horizontal.

## Archives (`Data\pak\*.pak`) — `analyse_lib.py`
- A 24-byte header `<6I` (…, offset, compressed size, raw size, flags) precedes each NUL-terminated name. Contents are zlib after 16 bytes.
- Archives are ordered by name, and the **first** one holding a file wins (`Addon_2704_0000` before `meshscene0000`…).
- One name can be two different files from two folders, sometimes in the same archive (`litter.ini`): use `pak_copies()`.
- Names may contain spaces, `&`, `'` and extra dots.

## Models (`.msh`) — `msh.py`, `acteurs.py`
- Header, textures (32-byte names), 24-byte materials, nodes. 16-byte vertices quantised within the node's bounds.
- Then, for sets: simple collision meshes, floor zones (`room_<n>_<ground>`, which choose footstep sounds).
- Human models share one skeleton (checksum `0x1e449a00`). A batch only has skin weights if bit 0x1 of its type is set.
- Sets: `_land_` is the ground, `bd_` textures are backdrops (scrolling and blue screen), `_sa_` nodes are moving parts such as doors.

## Animations (`.anm`) — `anm.py`
- One block per actor; run-length encoded 16-bit tracks. Local rotation is Rz·Ry·Rx.
- Tracks for props carry the node's name (`gun_ca_`, `carbody_ca_`), in the actor's frame.
- The matching `.fx` file holds timed events (sounds, shots).

## Scenes (`.flm` + `.ini`) — `flm.py`
- A `.flm` is a graph of nodes: 0 pass, 1 animation, 2 path, 3 decision, 4 variable, 5/6/8 actors and objects, 7 camera, 9 command
  (`fx_…`, camera filters, backdrop speed).
- Random draws use `x = x*0x19660d + 0x3c6ef35f`, with the seed reset to 0 at each start: with the same variables, a scene always
  plays the same way. `ai_` and `_debug` scenes use another generator.
- The `.ini` gives roles, props (`[metaprops]`), sliders, duration (tenths of a second) and categories.

## Films (`.trl`) — `trl.py`
Machinimax does not write films for the game; `trl.py` only reads them.
- 0x10A0-byte header, then blocks `{type, size}`. Type 1 is a scene, type 2 a star, type 5 a checksum of everything before it.
- A scene holds actors (role, `.hd` head, costume and layers), 0x50-byte placed props (4x3 matrix at 0x20) and a 0xA4-byte tail with weather
  (+0x20, +0x40) and camera (enabled at +0x44, keys at +0x4C and +0x78, movement at +0x70).
- Costume layers: 0 texture piece, 1 model piece, 2 eye make-up colour, 3 eye make-up, 4 lips, 5 beard, 6 mask, 7 hair, 8 hair colour,
  9 eye colour, 10/11 eyebrows, 12 nails, 13 tattoo.

## Heads and stars (`.hd`, `info.sm`) — `stars.py`, `fabrique_star.py`
- A head is 996 vertices in the order of `generic_head.msh`, with "fat" and "age" offset blocks.
- A StarMaker star is a folder in `Documents\The Movies\StarMaker`, referred to as `ud_<folder>`.
- Hair is painted twice (blended, then depth-tested) with the composed head texture, and `_sp` is its highlight, not a colour.

## Effects (`.par`, compiled `.mfx`) — `effets.py`
- Launched by `fx_<name> zangle(a) v3(x,y,z)`: millimetres and thousandths of a radian. The `.par` text wins over the `.mfx`.

## Sound (`Data\Audio\*.lug`, `.lps`) — `ambiance.py`, `vue3d.py`, `levres.py`
- `.lug` files are Lionhead segment files: concatenated WAVs, a 0x28C-byte record per sound, and named triggers.
- `META_SEX_X` becomes `X_MALE_n` / `X_FEMALE_n`, `META_PROP_X` depends on the held prop, `FOOTSTEP` on the ground.
- `.lps` files hold three mouth curves (E, O, A) computed from three frequency bands.

## Weather and texts — `meteo.py`, `machinima_textes.py`
- `weather.ini` lists the weather menu (names and flags); effects are laid on a 4 m grid, except under roofs.
- Texts are in `Data\text\<language>`. The language is the first line of `Data\language.txt`, otherwise `EN-UK`.

## Known gaps
- The film camera's timing words (+0x9C, +0xA0 of the scene tail) are only known from trials.
- Some particle rendering formulas are interpretations.
- The rule that picks one sound among a trigger's several has not been read.
