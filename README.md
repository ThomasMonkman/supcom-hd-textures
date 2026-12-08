# supcom-hd-textures

AI-upscaled unit textures for **Supreme Commander: Forged Alliance**, packaged
as one mod per faction. Each texture is written twice: a DXT `.dds` that
Forged Alliance and FAF load as normal, and a BC7 `.bc7.dds` copy that
rts-core-engine (a reimplementation of the game engine) uses instead
for better quality.

**This repository contains no game assets.** It holds only the scripts. You
generate the mods yourself from your own copy of the game.

## Before and after

Rendered in rts-core-engine with the base game's shading and team colour red. Close-ups at 1:1 pixels, original on the left:

**Aeon Specter**

![Aeon Specter: original and HD](docs/showcase/UAA0203_detail.webp)

**Cybran Renegade**

![Cybran Renegade: original and HD](docs/showcase/URA0203_detail.webp)

**Seraphim Vulthoo**

![Seraphim Vulthoo: original and HD](docs/showcase/XSA0203_detail.webp)

**UEF Fatboy (4096)**

![UEF Fatboy (4096): original and HD](docs/showcase/UEL0401_detail.webp)

**Aeon CZAR (4096)**

![Aeon CZAR (4096): original and HD](docs/showcase/UAA0310_detail.webp)

Whole units at two headings (original left, HD right; click for the full 4K image):

| | |
|---|---|
| ![UEF Fatboy (4096)](docs/showcase/UEL0401.webp)<br>UEF Fatboy (4096) | ![UEF Valiant](docs/showcase/UES0201.webp)<br>UEF Valiant |
| ![Aeon Exodus](docs/showcase/UAS0201.webp)<br>Aeon Exodus | ![Aeon Specter](docs/showcase/UAA0203.webp)<br>Aeon Specter |
| ![Cybran Salem](docs/showcase/URS0201.webp)<br>Cybran Salem | ![Cybran Renegade](docs/showcase/URA0203.webp)<br>Cybran Renegade |
| ![Seraphim Uashavoh](docs/showcase/XSS0201.webp)<br>Seraphim Uashavoh | ![Seraphim Vulthoo](docs/showcase/XSA0203.webp)<br>Seraphim Vulthoo |
| ![Aeon CZAR (4096)](docs/showcase/UAA0310.webp)<br>Aeon CZAR (4096) | |

Images are lossy WebP (quality 90) to keep the repository small.

## How it works

For every unit, `tools/build.py`:

1. reads the unit's blueprint and its LOD0 `Albedo`, `SpecTeam` and
   `NormalsTS` textures, taking FAF's files first (when given) and the base
   game's otherwise;
2. upscales them 4x: albedo (RGB) and each SpecTeam channel with
   4x-UltraSharp, each normal-map channel with RealESRGAN_x4plus;
3. resizes to the target size and writes `X.dds` (DXT1 if the alpha is fully
   opaque, else DXT5) and `X.bc7.dds` (BC7), each with a full mip chain;
4. writes a `Merge = true` unit blueprint pointing the unit's LOD0 at the new
   textures, and the mod's `mod_info.lua`.

### Sizes

| Unit | `.dds` (DXT) | `.bc7.dds` (BC7) |
|------|------|------|
| T1 | 1024 | 1024 |
| T2, T3, ACUs, experimentals | 2048 | 2048 |
| Experimentals at least 7 units long (largest of `SizeX`/`SizeY`/`SizeZ`) | 2048 | 4096 |

Units whose original textures are already at the target size are skipped,
as are units already built (use `--force` to rebuild).

Units drawn with another unit's textures (T2/T3 factories using the T1
factory's, Cybran shield upgrades, and so on) are not upscaled on their own.
The borrowers step at the end of a run builds the owner's HD textures at the
largest size its borrowers need, and gives each borrower a blueprint that
points at them.

### The `.bc7.dds` override

rts-core-engine loads `X.bc7.dds` in place of `X.dds` whenever the file
exists next to it. Forged Alliance never asks for `.bc7.dds` files, so it
ignores them and uses the DXT `.dds`. The same mod therefore works in both,
and the engine can use a larger BC7 copy than the DXT size.

## Setup

Python 3.11 or newer, and a GPU if possible (CUDA or Apple MPS; CPU works but
is slow).

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt      # for CUDA, install torch from pytorch.org first
python tools/get_weights.py          # downloads the models into weights/
```

The models are not part of this repository and keep their own licenses:

| File | Author | License |
|------|--------|---------|
| `4x-UltraSharp.pth` | Kim2091 ([huggingface.co/Kim2091/UltraSharp](https://huggingface.co/Kim2091/UltraSharp)) | CC BY-NC-SA 4.0 (non-commercial) |
| `RealESRGAN_x4plus.pth` | Xintao Wang et al. ([Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN)) | BSD-3-Clause |

## Usage

```sh
python tools/build.py --fa "<Forged Alliance folder>" aeon
python tools/build.py --fa "<Forged Alliance folder>" --faf ../fa all
python tools/build.py --fa "<Forged Alliance folder>" UAL0201 URL0107
python tools/build.py --fa "<Forged Alliance folder>" all --dry-run   # show the plan only
```

Targets are a faction (`uef`, `aeon`, `cybran`, `seraphim`), `all`, or unit
ids. Civilian and operation units are left out of faction targets unless you
pass `--civilians`. See `--help` for the size and format options.

Game data (`--fa`, and optionally `--faf`) may be:

- the Forged Alliance install folder or its `gamedata/` folder (reads the
  `.scd` archives, which are plain zips),
- an unpacked gamedata folder with loose `units/` and `meshes/` folders,
- for `--faf`: a git checkout of [FAForever/fa](https://github.com/FAForever/fa),
  or the FAF client's gamedata folder (`.nx2` archives). FAF's files override
  the base game's.

Locations can also come from environment variables (`HDTEX_FA`, `HDTEX_FAF`,
`HDTEX_WEIGHTS`, `HDTEX_WORK`, `HDTEX_MODS`, `HDTEX_PREVIEWS`) or a
`config.toml` in the repo root (copy `config.example.toml`). Defaults:
`weights/`, `work/`, `mods/` and `previews/` in the repo, all git-ignored.

## Output

```
mods/
  aeon-hd/                     (also uef-hd, cybran-hd, seraphim-hd)
    mod_info.lua
    units/UAL0201/
      UAL0201_unit.bp          Merge = true blueprint
      UAL0201_Albedo.dds       DXT, for Forged Alliance
      UAL0201_Albedo.bc7.dds   BC7, for rts-core-engine
      UAL0201_SpecTeam.dds / .bc7.dds
      UAL0201_NormalsTS.dds / .bc7.dds
previews/
  UAL0201_Albedo_1024.png      full-size RGBA copy of each texture
```

Copy a mod folder into your Forged Alliance / FAF `mods` folder and enable
it in the mod manager.

Albedos of units whose shaders never read the albedo's alpha (the UEF, Aeon
and Cybran unit shaders) are written as DXT1, half the size of DXT5 with the
same colour; Seraphim (alpha is team colour) and the CZAR (glow) keep DXT5.
The `.bc7.dds` files keep the alpha either way.

### One mod for everything

```
python tools/combine.py              # mods/all-hd: every faction mod's units
```

`all-hd` holds the four faction mods' units in one mod, its files hard-linked
to theirs (no extra disk space). It conflicts with the faction mods, so the mod
manager won't enable it alongside them. Run it again after building more units.

### Re-encoding

The preview PNGs let you re-encode without upscaling again:
`python tools/dds.py reencode mods/aeon-hd previews`.

## Release zips

```
python tools/package.py              # dist/: every mod, both formats in one
```

Each mod (the four factions and `all-hd`) ships once, with both formats:
Forged Alliance / FAF load the DXT `.dds` files and never look at the
`.bc7.dds` ones, and rts-core-engine loads `X.bc7.dds` where a blueprint names
`X.dds`. `--variants fa` or `--variants engine` packs one format only (a
smaller download for one game). Each zip unpacks to `<mod>/` in the
game's `mods` folder. A mod over the limit (`--limit-mb`, default 3000 MiB of
uncompressed files, so each zip stays under GitHub's 2 GiB per release asset) is split into `.part1.zip`, `.part2.zip`,
...: unzip every part into the same `mods` folder. `dist/SHA256SUMS` lists
the zips.

## Comparison renders (optional)

`tools/compare/compare.py` renders before/after sheets
(`previews/<faction>/<UNIT>.png`) with an rts-core-engine build. It is tied to
that engine: pass `--engine <path to the rts-core-engine binary>` (or set
`engine` in `config.toml`). Shots are taken on Seton's Clutch by default; for
another map pass `--map`, `--land-spot`, `--water-spot` and `--water-height`.
`--look classic` draws with the base game's shading (the README's images), `--look faf`
with FAF's; by default the engine picks by the game data.

`tools/compare/showcase.py <out> <quality> <UNIT> ...` turns sheets into the
README's images (`docs/showcase/`): the sheet as lossy WebP, and a 1:1 crop of
the unit, original beside HD.

## License

The scripts are MIT licensed (see `LICENSE`).

The mods are not: Supreme Commander and its art belong to their owners, and
the textures are derived from that art. Each mod carries a `LICENSE.txt`
(written by `hdunit.write_mod_info`, so every built or combined mod has one):
use it with your own copy of the game, share it unchanged and free of charge,
no commercial use (4x-UltraSharp is also CC BY-NC-SA 4.0), with credits for
the upscaling models.
