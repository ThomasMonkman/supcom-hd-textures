"""Tiled 4x upscaling with a spandrel-loaded model (CUDA, Apple MPS or CPU).

usage: upscale.py <model.pth> <in_dir> <out_dir> [--tile 256] [--device auto]
       upscales every PNG in in_dir (as RGB) into out_dir
"""
import argparse
import os

import numpy as np
import torch
from PIL import Image


def device(name="auto"):
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


class Upscaler:
    def __init__(self, weights, dev="auto", tile=256, pad=16):
        from spandrel import ModelLoader

        self.dev = device(dev) if isinstance(dev, str) else dev
        self.model = ModelLoader().load_from_file(weights).to(self.dev).eval()
        self.tile, self.pad = tile, pad

    def __call__(self, img):
        """uint8 HxWx3 -> uint8 (sH)x(sW)x3, tile by tile with overlap."""
        m, s, tile, pad = self.model, self.model.scale, self.tile, self.pad
        x = torch.from_numpy(np.ascontiguousarray(img)).permute(2, 0, 1)[None].float().div(255)
        _, _, h, w = x.shape
        out = torch.zeros(1, 3, h * s, w * s)
        for y0 in range(0, h, tile):
            for x0 in range(0, w, tile):
                y1, x1 = min(y0 + tile, h), min(x0 + tile, w)
                py0, px0 = max(y0 - pad, 0), max(x0 - pad, 0)
                py1, px1 = min(y1 + pad, h), min(x1 + pad, w)
                with torch.no_grad():
                    t = m(x[..., py0:py1, px0:px1].to(self.dev)).float().cpu()
                out[..., y0 * s:y1 * s, x0 * s:x1 * s] = t[
                    ..., (y0 - py0) * s:(y1 - py0) * s, (x0 - px0) * s:(x1 - px0) * s
                ]
        return (out[0].clamp(0, 1).permute(1, 2, 0).numpy() * 255 + 0.5).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("in_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--tile", type=int, default=256)
    ap.add_argument("--device", default="auto")
    a = ap.parse_args()
    up = Upscaler(a.model, a.device, a.tile)
    os.makedirs(a.out_dir, exist_ok=True)
    for f in sorted(os.listdir(a.in_dir)):
        if f.lower().endswith(".png"):
            img = np.asarray(Image.open(os.path.join(a.in_dir, f)).convert("RGB"))
            Image.fromarray(up(img)).save(os.path.join(a.out_dir, f))
            print(f, flush=True)


if __name__ == "__main__":
    main()
