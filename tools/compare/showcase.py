"""README showcase: each unit's 4K sheet as lossy WebP, plus a 1:1 crop of
the unit's middle, original beside HD (top row of the sheet).

usage: showcase.py [--previews DIR] <out_dir> <quality> <UNIT> [...]
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402

FACTION = {"E": "uef", "A": "aeon", "R": "cybran", "S": "seraphim"}
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out")
ap.add_argument("quality", type=int)
ap.add_argument("units", nargs="+", metavar="UNIT")
config.add_args(ap)
a = ap.parse_args()
config.resolve(a)
out, q, units, PREVIEWS = a.out, a.quality, a.units, a.previews
os.makedirs(out, exist_ok=True)
try:
    font = ImageFont.truetype("DejaVuSans.ttf", 28)
except OSError:
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    except OSError:
        font = ImageFont.load_default(28)
for u in units:
    sheet = Image.open(f"{PREVIEWS}/{FACTION[u[1]]}/{u}.png").convert("RGB")
    sheet.save(f"{out}/{u}.webp", quality=q, method=6)
    tw, th = sheet.width // 2, sheet.height // 2
    orig, hd = sheet.crop((0, 0, tw, th)), sheet.crop((tw, 0, 2 * tw, th))
    # the crop centres on where the two differ most (the unit), not the frame
    d = np.abs(np.asarray(orig, int) - np.asarray(hd, int)).sum(-1)
    d[:80] = 0  # the label
    ys, xs = np.nonzero(d > 12)
    cx, cy = (int(np.median(xs)), int(np.median(ys))) if len(xs) else (tw // 2, th // 2)
    cw, ch = 900, 600
    x0, y0 = min(max(cx - cw // 2, 0), tw - cw), min(max(cy - ch // 2, 0), th - ch)
    crop = Image.new("RGB", (2 * cw + 8, ch))
    crop.paste(orig.crop((x0, y0, x0 + cw, y0 + ch)), (0, 0))
    crop.paste(hd.crop((x0, y0, x0 + cw, y0 + ch)), (cw + 8, 0))
    dr = ImageDraw.Draw(crop)
    for i, label in enumerate(("original", "HD")):
        x = i * (cw + 8) + 12
        dr.rectangle((x - 6, 8, x + dr.textlength(label, font=font) + 6, 44), fill=(0, 0, 0))
        dr.text((x, 10), label, fill=(240, 240, 240), font=font)
    crop.save(f"{out}/{u}_detail.webp", quality=q, method=6)
    print(u, os.path.getsize(f"{out}/{u}.webp") >> 10, "KB sheet,", os.path.getsize(f"{out}/{u}_detail.webp") >> 10, "KB detail")
