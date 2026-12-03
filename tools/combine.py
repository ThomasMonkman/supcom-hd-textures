"""One mod holding several built mods' units (by default all four factions'),
for players who want everything with a single switch.

usage: combine.py [--name all-hd] [--mods DIR] [--copy] [<mod> ...]

Each unit folder goes into mods/<name>/units/, with its merge blueprint's
texture paths pointed at the new mod. Files are hard-linked, not copied, so
the combined mod takes no extra disk space (--copy to copy them instead);
the faction mods are left as they are, and it conflicts with them (the mod
manager won't enable both). Run it again after building more units.
"""
import argparse
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import hdunit  # noqa: E402
from build import MOD_NAMES  # noqa: E402


def link(src, dst, copy):
    if not copy:
        try:
            os.link(src, dst)
            return
        except OSError:
            pass  # another volume, or links unsupported
    shutil.copy2(src, dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="*", metavar="mod", help="mods to combine (default: the four faction mods)")
    ap.add_argument("--name", default="all-hd", help="the combined mod's folder name")
    ap.add_argument("--copy", action="store_true", help="copy files instead of hard-linking them")
    config.add_args(ap)
    a = ap.parse_args()
    config.resolve(a)

    sources = a.sources or list(MOD_NAMES.values())
    out = os.path.join(a.mods, a.name)
    if a.name in sources:
        ap.error(f"{a.name} is one of the mods being combined")
    seen = {}
    for mod in sources:
        units = os.path.join(a.mods, mod, "units")
        if not os.path.isdir(units):
            ap.error(f"{units} not found: build that mod first")
        for u in os.listdir(units):
            if u in seen:
                ap.error(f"{u} is in both {seen[u]} and {mod}")
            seen[u] = mod
    shutil.rmtree(out, ignore_errors=True)
    files = 0
    for u, mod in sorted(seen.items()):
        src, dst = os.path.join(a.mods, mod, "units", u), os.path.join(out, "units", u)
        if not os.path.isdir(src):
            continue
        os.makedirs(dst)
        for f in os.listdir(src):
            if f.endswith(".bp"):
                with open(os.path.join(src, f)) as fh:
                    text = fh.read()
                for m in sources:
                    text = text.replace(f'"/mods/{m}/', f'"/mods/{a.name}/')
                with open(os.path.join(dst, f), "w") as fh:
                    fh.write(text)
            else:
                link(os.path.join(src, f), os.path.join(dst, f), a.copy)
            files += 1
    # enabled with one of its sources, a unit would be merged twice
    hdunit.write_mod_info(a.mods, a.name, conflicts=sources)
    print(f"{a.name}: {len(seen)} units, {files} files from {', '.join(sources)}")


if __name__ == "__main__":
    main()
