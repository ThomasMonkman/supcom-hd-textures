"""One unit's textures: upscale (4x) and pack into a mod.

Albedo goes through the upscaler as RGB (its alpha is resized, and kept
1-bit when the original is); SpecTeam and NormalsTS one channel at a time,
each as a grey RGB image. Upscaled channels are cached in <work>/<UNIT>/ so
the unit can be packed again at another size without upscaling again.
"""
import os
import shutil
import uuid

import numpy as np
from PIL import Image

import dds
from gamedata import KINDS

MODELS = {"color": "4x-UltraSharp.pth", "normals": "RealESRGAN_x4plus.pth"}
# Techniques that never read the albedo's alpha, in FAF's mesh.fx (the PBR and
# older UEF / Cybran / Aeon unit shaders take only its rgb) and rts-core-engine.
# Seraphim's (team colour) and AeonCZAR's (glow) read it; so do alpha-tested ones.
ALPHA_UNUSED_SHADERS = {"Unit", "UEFNavy", "Insect", "CybranNavy", "Aeon", "AeonNavy"}


def albedo_alpha_unused(info):
    """No technique the unit draws with reads its albedo's alpha: the DXT albedo
    is written as DXT1, half DXT5's size (its colour block is DXT1's, so the
    colour is the same). The BC7 keeps the alpha."""
    return bool(info.shaders) and info.shaders <= ALPHA_UNUSED_SHADERS
MODEL_FOR = {"Albedo": "color", "SpecTeam": "color", "NormalsTS": "normals"}


class Models:
    """The two upscalers, loaded on first use."""

    def __init__(self, weights, device="auto", tile=256):
        self.weights, self.device, self.tile, self.loaded = weights, device, tile, {}
        for f in MODELS.values():
            if not os.path.exists(os.path.join(weights, f)):
                raise FileNotFoundError(f"{os.path.join(weights, f)} missing: run tools/get_weights.py")

    def __getitem__(self, key):
        if key not in self.loaded:
            from upscale import Upscaler

            self.loaded[key] = Upscaler(os.path.join(self.weights, MODELS[key]), self.device, self.tile)
        return self.loaded[key]


def _channels(kind):
    return ["rgb"] if kind == "Albedo" else [str(c) for c in range(4)]


def upscale(gd, info, models, work):
    """Upscaled channels in <work>/<UNIT>/up/ (reused when already there)."""
    d = os.path.join(work, info.id)
    up = os.path.join(d, "up")
    os.makedirs(up, exist_ok=True)
    for kind in KINDS:
        src = os.path.join(d, f"{kind}_src.png")
        if not os.path.exists(src):
            gd.open_image(info.textures[kind]).convert("RGBA").save(src)
        a = None
        for c in _channels(kind):
            out = os.path.join(up, f"{kind}_{c}.png")
            if os.path.exists(out):
                continue
            if a is None:
                a = np.asarray(Image.open(src))
            img = a[..., :3] if c == "rgb" else np.repeat(a[..., int(c):int(c) + 1], 3, -1)
            Image.fromarray(models[MODEL_FOR[kind]](img)).save(out + ".tmp.png")
            os.replace(out + ".tmp.png", out)  # only complete files count as cached


def _grey(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(np.float32).mean(-1)


def _fit(a, n):
    """Longest side to n."""
    h, w = a.shape[:2]
    return a if max(h, w) == n else dds.resize(a, (round(w * n / max(h, w)), round(h * n / max(h, w))))


def merged(info, work):
    """Full-size (4x) RGBA per kind from the cached channels."""
    d = os.path.join(work, info.id)
    up = os.path.join(d, "up")
    rgb = np.asarray(Image.open(f"{up}/Albedo_rgb.png").convert("RGB"))
    src_alpha = np.asarray(Image.open(f"{d}/Albedo_src.png"))[..., 3:4]
    alpha = dds.resize(src_alpha, (rgb.shape[1], rgb.shape[0]))
    if len(np.unique(src_alpha)) <= 2:
        alpha = np.where(alpha >= 128, 255, 0).astype(np.uint8)  # 1-bit alpha stays 1-bit
    tex = {"Albedo": np.dstack([rgb, alpha])}
    for kind in ("SpecTeam", "NormalsTS"):
        tex[kind] = np.dstack([np.clip(_grey(f"{up}/{kind}_{c}.png") + 0.5, 0, 255).astype(np.uint8) for c in range(4)])
    return tex


def mod_path(mod, unit, kind):
    """The game path of a texture in a generated mod."""
    return f"/mods/{mod}/units/{unit}/{unit}_{kind}.dds"


def write_merge_bp(mods, mod, unit, owner=None):
    """A Merge=true blueprint pointing the unit's LOD0 at HD textures (its own, or owner's)."""
    owner = owner or (mod, unit)
    d = os.path.join(mods, mod, "units", unit)
    os.makedirs(d, exist_ok=True)
    fields = "".join(f'                    {f} = "{mod_path(*owner, k)}",\n' for k, f in KINDS.items())
    with open(os.path.join(d, f"{unit}_unit.bp"), "w") as fh:
        fh.write(
            f'UnitBlueprint {{\n    Merge = true,\n    BlueprintId = "{unit.lower()}",\n    Display = {{\n        Mesh = {{\n'
            f"            LODs = {{\n                {{\n{fields}                }},\n            }},\n        }},\n    }},\n}}\n"
        )


REPO_URL = "https://github.com/ThomasMonkman/supcom-hd-textures"


def mod_uid(mod):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"hd-textures/{mod}"))


MOD_LICENSE = f"""\
Supreme Commander HD textures
{REPO_URL}

The textures in this mod are 4x AI upscales of the unit textures of
Supreme Commander: Forged Alliance. That game and its art belong to their
owners (Gas Powered Games / Square Enix); the textures are derived from it
and no rights in the original art are granted here.

You may use this mod with your own copy of the game, and share it unchanged
and free of charge, with this file. You may not sell it or use it
commercially. It comes with no warranty of any kind.

Upscaling models used:
  4x-UltraSharp by Kim2091 (https://huggingface.co/Kim2091/UltraSharp),
    CC BY-NC-SA 4.0: albedo and SpecTeam textures
  RealESRGAN_x4plus by Xintao Wang et al.
    (https://github.com/xinntao/Real-ESRGAN), BSD-3-Clause: normal maps

The scripts that build this mod are MIT licensed: see the repository.
"""


def write_mod_info(mods, mod, conflicts=()):
    """`conflicts`: mods it can't be enabled with (by folder name). Also
    writes the mod's LICENSE.txt."""
    os.makedirs(os.path.join(mods, mod), exist_ok=True)
    with open(os.path.join(mods, mod, "LICENSE.txt"), "w") as f:
        f.write(MOD_LICENSE)
    with open(os.path.join(mods, mod, "mod_info.lua"), "w") as f:
        f.write(
            f'name = "{mod} HD textures"\nuid = "{mod_uid(mod)}"\nversion = 1\ncopyright = "Derived from Supreme Commander art; see LICENSE.txt"\n'
            'description = "Albedo, specteam and normal maps upscaled (4x-UltraSharp / RealESRGAN_x4plus): '
            '2048 for T2, T3 and experimentals, 1024 for T1."\n'
            f'author = "{REPO_URL}"\nurl = "{REPO_URL}"\nselectable = true\nenabled = true\nexclusive = false\nui_only = false\n'
            "requires = {}\nrequiresNames = {}\n"
            f"conflicts = {{{', '.join(repr(mod_uid(c)).replace(chr(39), chr(34)) for c in conflicts)}}}\n"
            "before = {}\nafter = {}\n"
        )


def pack(info, work, mods, mod, size, bc7_size=None, previews=None, fmt="both", write_bp=True):
    """Write the unit's textures (and its merge blueprint) into mods/<mod>/."""
    unit = info.id
    d = os.path.join(mods, mod, "units", unit)
    os.makedirs(d, exist_ok=True)
    if previews:
        os.makedirs(previews, exist_ok=True)
    big = bc7_size if bc7_size and bc7_size != size and fmt == "both" else None
    out = []
    for kind, full in merged(info, work).items():
        path = os.path.join(d, f"{unit}_{kind}.dds")
        a = _fit(full, size)
        opaque = kind == "Albedo" and albedo_alpha_unused(info)
        if big:
            b = _fit(full, big)
            r = dds.write_dxt(path, dds.opaque(a) if opaque else a) + "+" + dds.write_bc7(dds.bc7_path(path), b, kind) + f"@{big}"
            if previews:
                Image.fromarray(b).save(os.path.join(previews, f"{unit}_{kind}_{big}.png"))
        else:
            r = dds.write(path, a, kind, fmt, opaque)
        if previews:
            Image.fromarray(a).save(os.path.join(previews, f"{unit}_{kind}_{size}.png"))
        out.append(f"{kind} {a.shape[1]}x{a.shape[0]} {r}")
    write_mod_info(mods, mod)
    if write_bp:
        write_merge_bp(mods, mod, unit)
    return out


def clean(info, work):
    shutil.rmtree(os.path.join(work, info.id), ignore_errors=True)
