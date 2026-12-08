"""Release zips of built mods, each under GitHub's 2 GiB asset limit.

usage: package.py [--out dist] [--variants both] [--limit-mb 3000] [--jobs N] [<mod> ...]

Default mods: the four faction mods and all-hd (tools/combine.py). Variants
(default both: one zip set that works in either game):
  both    both, as built: Forged Alliance / FAF load X.dds and never ask
          for X.bc7.dds; rts-core-engine loads X.bc7.dds in its place
  fa      X.dds (DXT) only: Forged Alliance / FAF
  engine  X.bc7.dds only: rts-core-engine (it loads X.bc7.dds when the
          blueprint names X.dds, so the DXT files aren't needed)

Each zip holds <mod>/ (mod_info.lua, LICENSE.txt, units/...), so it's unzipped straight
into the game's mods folder. A mod too big for one zip is split by unit
folder into <mod>-<variant>.part1.zip, .part2.zip, ...: unzip every part
into the same mods folder. Entries are deflated (level 1: DDS files shrink
to about half) with fixed timestamps, so the same files give the same zip.
SHA256SUMS lists every zip.
"""
import argparse
import hashlib
import os
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
from build import MOD_NAMES  # noqa: E402

VARIANTS = {
    "fa": lambda f: not f.endswith(".bc7.dds"),
    "engine": lambda f: not f.endswith(".dds") or f.endswith(".bc7.dds"),
    "both": lambda f: True,
}
EPOCH = (2020, 1, 1, 0, 0, 0)


def add(z, path, arc):
    info = zipfile.ZipInfo(arc, EPOCH)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    with open(path, "rb") as f:
        z.writestr(info, f.read(), compresslevel=1)


def package(mods, mod, variant, out, limit):
    """Writes the mod's zip(s) for one variant; returns their names."""
    keep = VARIANTS[variant]
    root = os.path.join(mods, mod)
    # mod_info.lua and LICENSE.txt go in every part
    # (hidden files, such as macOS's .DS_Store, are left out everywhere)
    top = sorted(f for f in os.listdir(root) if not f.startswith(".") and os.path.isfile(os.path.join(root, f)))
    if "LICENSE.txt" not in top:
        raise SystemExit(f"{mod} has no LICENSE.txt: run tools/combine.py or rebuild it")
    units = []
    for u in sorted(os.listdir(os.path.join(root, "units"))):
        d = os.path.join(root, "units", u)
        if u.startswith("."):
            continue
        files = sorted(f for f in os.listdir(d) if keep(f) and not f.startswith("."))
        if files:  # (a borrower's folder is its blueprint alone)
            units.append((u, [(os.path.join(d, f), f"{mod}/units/{u}/{f}") for f in files]))
    # parts: whole unit folders, cut where the next folder's raw size could
    # pass the limit (compressed, it's smaller: the parts end up under it)
    parts, cur, size = [], [], 0
    for u, files in units:
        raw = sum(os.path.getsize(p) for p, _ in files)
        if cur and size + raw > limit:
            parts.append(cur)
            cur, size = [], 0
        cur.append((u, files))
        size += raw
    parts.append(cur)
    names = []
    for i, part in enumerate(parts):
        name = f"{mod}-{variant}.zip" if len(parts) == 1 else f"{mod}-{variant}.part{i + 1}.zip"
        tmp = os.path.join(out, name + ".tmp")
        with zipfile.ZipFile(tmp, "w") as z:
            for f in top:
                add(z, os.path.join(root, f), f"{mod}/{f}")
            for _, files in part:
                for p, arc in files:
                    add(z, p, arc)
        os.replace(tmp, os.path.join(out, name))
        names.append(name)
    return names


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="*", metavar="mod", help="mods to package (default: the faction mods and all-hd)")
    ap.add_argument("--out", default=None, help="output folder (default: dist/ in the repo)")
    ap.add_argument("--variants", default="both", help="comma-separated: " + ", ".join(VARIANTS))
    ap.add_argument("--limit-mb", type=int, default=3000, help="most uncompressed MiB in one zip (DDS files deflate to about 60%%, so 3000 keeps zips under GitHub's 2048 MiB; a zip over 2 GiB is reported)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    config.add_args(ap)
    a = ap.parse_args()
    config.resolve(a)
    variants = a.variants.split(",")
    for v in variants:
        if v not in VARIANTS:
            ap.error(f"unknown variant {v}")
    sources = a.sources or [*MOD_NAMES.values(), "all-hd"]
    sources = [m for m in sources if os.path.isdir(os.path.join(a.mods, m))] if not a.sources else sources
    out = a.out or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist")
    os.makedirs(out, exist_ok=True)
    jobs = [(m, v) for m in sources for v in variants]
    with ProcessPoolExecutor(a.jobs) as ex:
        futures = [(m, v, ex.submit(package, a.mods, m, v, out, a.limit_mb << 20)) for m, v in jobs]
        names = []
        for m, v, f in futures:
            for n in f.result():
                print(f"{n}: {os.path.getsize(os.path.join(out, n)) / 2**20:.0f} MiB", flush=True)
                names.append(n)
    with open(os.path.join(out, "SHA256SUMS"), "w") as f:
        f.writelines(f"{sha256(os.path.join(out, n))}  {n}\n" for n in sorted(names))
    over = [n for n in names if os.path.getsize(os.path.join(out, n)) > 2048 << 20]
    if over:
        print("over 2 GiB:", ", ".join(over))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
