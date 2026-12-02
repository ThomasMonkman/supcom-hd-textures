"""Download the two upscaling models into the weights folder.

  4x-UltraSharp.pth      by Kim2091, CC BY-NC-SA 4.0 (non-commercial, share-alike)
                         https://huggingface.co/Kim2091/UltraSharp
  RealESRGAN_x4plus.pth  by Xintao Wang et al., BSD-3-Clause
                         https://github.com/xinntao/Real-ESRGAN

usage: get_weights.py [--weights DIR]
"""
import argparse
import hashlib
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

WEIGHTS = {
    "4x-UltraSharp.pth": (
        "https://huggingface.co/Kim2091/UltraSharp/resolve/main/4x-UltraSharp.pth",
        "a5812231fc936b42af08a5edba784195495d303d5b3248c24489ef0c4021fe01",
    ),
    "RealESRGAN_x4plus.pth": (
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
        "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
    ),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    config.add_args(ap, ["weights"])
    a = ap.parse_args()
    config.resolve(a, ["weights"])
    os.makedirs(a.weights, exist_ok=True)
    ok = True
    for name, (url, digest) in WEIGHTS.items():
        path = os.path.join(a.weights, name)
        if not os.path.exists(path):
            print(f"downloading {name}", flush=True)
            urllib.request.urlretrieve(url, path + ".part")
            os.replace(path + ".part", path)
        if sha256(path) == digest:
            print(f"{name} ok")
        else:
            print(f"{name}: checksum differs from the expected file ({path})")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
