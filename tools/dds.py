"""DDS writers, each with a full mip chain down to 4x4.

  write_dxt: DXT for Forged Alliance via quicktex (rgbcx): DXT1 when the
             alpha is fully opaque, else DXT5.
  write_bc7: BC7 (DX10 header) via etcpak's bc7enc, weighted per texture kind.
  write:     fmt "both" (default) writes X.dds (DXT) and X.bc7.dds (BC7) side
             by side; rts-core-engine loads X.bc7.dds in place of X.dds when
             present, Forged Alliance ignores it. "dxt" or "bc7" writes one.
             `opaque_dxt`: the DXT ignores the alpha (written as DXT1: no shader
             reads it, see hdunit.albedo_alpha_unused).

Re-encoding keeps each albedo's DXT1 / DXT5 choice: a DXT1 albedo stays DXT1.

usage: dds.py reencode <mod_dir> <previews_dir> [--format both|dxt|bc7] [--jobs N]
       re-encodes every unit texture in a mod from its full-size RGBA preview PNG
"""
import argparse
import glob
import os
import struct

import numpy as np
from PIL import Image

QUICKTEX_LEVEL = 18
FORMATS = ("both", "dxt", "bc7")


def resize(a, size, f=Image.LANCZOS):
    # Per channel: Pillow premultiplies an RGBA image's alpha when resizing.
    return np.dstack([np.asarray(Image.fromarray(a[..., c]).resize(size, f)) for c in range(a.shape[2])])


def _mips(rgba, encode):
    levels, lv = [], rgba
    while lv.shape[0] >= 4 and lv.shape[1] >= 4:
        levels.append(encode(np.ascontiguousarray(lv), lv.shape[1], lv.shape[0]))
        lv = resize(lv, (max(lv.shape[1] // 2, 1), max(lv.shape[0] // 2, 1)), Image.BOX)
    return levels


def _header(h, w, levels, fourcc, size=128):
    hdr = bytearray(size)
    hdr[0:4] = b"DDS "
    struct.pack_into("<7I", hdr, 4, 124, 0xA1007, h, w, len(levels[0]), 0, len(levels))
    struct.pack_into("<2I4s", hdr, 76, 32, 0x4, fourcc)
    struct.pack_into("<I", hdr, 108, 0x401008)
    return hdr


def bc7_params(kind):
    import etcpak

    q = etcpak.BC7CompressBlockParams()
    if kind == "NormalsTS":
        q.m_weights = [1, 8, 1, 8]  # the shader's normal is .g and .a; r/b only in a few effects
    elif kind == "SpecTeam":
        q.init_linear_weights()  # data channels (alpha: team colour mask), not colour
    return q  # Albedo: bc7enc's perceptual weights


def write_bc7(path, rgba, kind):
    import etcpak

    q = bc7_params(kind)
    levels = _mips(rgba, lambda a, w, h: etcpak.compress_bc7(a.tobytes(), w, h, q))
    hdr = _header(rgba.shape[0], rgba.shape[1], levels, b"DX10", 148)
    struct.pack_into("<5I", hdr, 128, 98, 3, 0, 1, 0)  # DXGI_FORMAT_BC7_UNORM, TEXTURE2D, array 1
    with open(path, "wb") as f:
        f.write(bytes(hdr) + b"".join(levels))
    return "BC7"


def write_dxt(path, rgba):
    from quicktex import RawTexture
    from quicktex.s3tc.bc1 import BC1Encoder
    from quicktex.s3tc.bc3 import BC3Encoder

    bc1 = bool((rgba[..., 3] == 255).all())
    # never 3-colour BC1: its index 3 is transparent black
    enc = BC1Encoder(QUICKTEX_LEVEL, BC1Encoder.ColorMode.FourColor) if bc1 else BC3Encoder(QUICKTEX_LEVEL)
    levels = _mips(rgba, lambda a, w, h: bytes(enc.encode(RawTexture.frombytes(a.tobytes(), w, h))))
    hdr = _header(rgba.shape[0], rgba.shape[1], levels, b"DXT1" if bc1 else b"DXT5")
    with open(path, "wb") as f:
        f.write(bytes(hdr) + b"".join(levels))
    return "DXT1" if bc1 else "DXT5"


def bc7_path(path):
    return path[:-4] + ".bc7.dds"


def opaque(rgba):
    """`rgba` with its alpha at 255 (so it encodes as DXT1)."""
    a = rgba.copy()
    a[..., 3] = 255
    return a


def write(path, rgba, kind, fmt="both", opaque_dxt=False):
    dxt = opaque(rgba) if opaque_dxt else rgba
    if fmt == "bc7":
        return write_bc7(path, rgba, kind)
    if fmt == "both":
        write_bc7(bc7_path(path), rgba, kind)
        return write_dxt(path, dxt) + "+BC7"
    return write_dxt(path, dxt)


def _reencode_unit(args):
    d, previews, fmt = args
    unit = os.path.basename(d)
    out = []
    for p in sorted(p for p in glob.glob(f"{d}/*.dds") if not p.endswith(".bc7.dds")):
        kind = os.path.basename(p)[len(unit) + 1:-4]
        src = [s for s in glob.glob(f"{previews}/{unit}_{kind}_*.png") if s.rsplit("_", 1)[1][:-4].isdigit()]
        src.sort(key=lambda s: -int(s.rsplit("_", 1)[1][:-4]))
        if not src:
            out.append(f"{unit} {kind} NO-PREVIEW")
            continue
        a = np.asarray(Image.open(src[0]).convert("RGBA"))
        # each file keeps its own size (the .bc7.dds may be larger than the .dds)
        targets = {"dxt": p, "bc7": bc7_path(p) if os.path.exists(bc7_path(p)) else p}
        with open(p, "rb") as fh:
            fourcc = fh.read(88)[84:88]
        for f in [f for f in FORMATS[1:] if fmt in (f, "both")]:
            with open(targets[f], "rb") as fh:
                h, w = struct.unpack_from("<2I", fh.read(20), 12)
            b = a if a.shape[:2] == (h, w) else resize(a, (w, h))
            if f == "dxt" and kind == "Albedo" and fourcc == b"DXT1":
                b = opaque(b)
            r = write_dxt(p, b) if f == "dxt" else write_bc7(bc7_path(p) if fmt == "both" else p, b, kind)
            out.append(f"{unit} {kind} {w} {r}")
    return out


def main():
    from multiprocessing import Pool

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["reencode"])
    ap.add_argument("mod_dir", help="a generated mod folder (holding units/)")
    ap.add_argument("previews_dir")
    ap.add_argument("--format", choices=FORMATS, default="both")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    dirs = sorted(glob.glob(os.path.join(a.mod_dir, "units", "*", "")))
    with Pool(a.jobs) as p:
        for lines in p.imap_unordered(_reencode_unit, [(d.rstrip("/"), a.previews_dir, a.format) for d in dirs]):
            print("\n".join(lines), flush=True)


if __name__ == "__main__":
    main()
