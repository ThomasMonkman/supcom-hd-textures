"""Build HD texture mods from your own copy of Forged Alliance.

usage: build.py [options] <target> [<target> ...]
  target: a faction (uef, aeon, cybran, seraphim), "all", or unit ids (UAL0201)

For each unit: upscale its LOD0 Albedo / SpecTeam / NormalsTS 4x, resize to
the target size and write DXT (.dds) + BC7 (.bc7.dds) textures and a merge
blueprint into its faction's mod. Skipped: units already built (unless
--force), units whose original textures are already at the target size, and
units drawn with another unit's textures (the borrowers step gives those a
blueprint pointing at the owner's HD textures instead).

Sizes: T1 1024, everything else 2048; experimentals whose largest blueprint
dimension (SizeX/Y/Z) is at least --big-length get a 4096 .bc7.dds (the DXT
.dds stays 2048).
"""
import argparse
import os
import sys
import time
from collections import defaultdict
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import hdunit  # noqa: E402
from gamedata import FACTIONS, GameData, dds_size  # noqa: E402

MOD_NAMES = {"uef": "uef-hd-2048", "aeon": "aeon-hd", "cybran": "cybran-hd", "seraphim": "seraphim-hd"}
DEFAULT_SIZES = SimpleNamespace(t1_size=1024, t2_size=2048, big_size=4096, big_length=7.0, size=None, bc7_size=None)


def sizes(info, a):
    """(DXT size, BC7 size) for a unit."""
    size = a.size or (a.t1_size if info.tech == "TECH1" else a.t2_size)
    big = info.tech == "EXPERIMENTAL" and max(info.size) >= a.big_length
    bc7 = a.bc7_size or (a.big_size if big else size)
    return size, max(bc7, size)


def original_size(gd, info):
    return max(dds_size(gd.read(info.textures["Albedo"])[:20]))


def mod_for(info, a):
    return a.mod or MOD_NAMES[info.faction]


def plan(gd, info, a):
    """(action, detail): action is build, skip or borrow."""
    missing = [k for k, p in info.textures.items() if not gd.exists(p)]
    if missing:
        return "skip", "no " + "/".join(missing)
    if info.owner is None:
        return "skip", "textures outside /units/: " + info.textures["Albedo"]
    if info.owner != info.id:
        return "borrow", f"uses {info.owner}'s textures"
    if info.faction is None and not a.mod:
        return "skip", "no faction"
    size, bc7 = sizes(info, a)
    orig = original_size(gd, info)
    if orig >= bc7:
        return "skip", f"original already {orig}"
    bp = os.path.join(a.mods, mod_for(info, a), "units", info.id, f"{info.id}_unit.bp")
    if os.path.exists(bp) and not a.force:
        return "skip", "already built"
    return "build", f"{orig} -> {size}" + (f" (bc7 {bc7})" if bc7 != size else "")


def build_one(gd, info, models, a, size, bc7, mod, write_bp=True, keep=False):
    t = time.time()
    hdunit.upscale(gd, info, models, a.work)
    out = hdunit.pack(info, a.work, a.mods, mod, size, bc7, a.previews, a.format, write_bp)
    if not (a.keep_work or keep):
        hdunit.clean(info, a.work)
    return out, time.time() - t


def borrowers(gd, units, models, a):
    """Merge blueprints for units drawn with another unit's textures, building
    the owner's HD textures (at the largest size its borrowers need) when missing."""
    groups = defaultdict(list)
    for u in units:
        if u.owner and u.owner != u.id and gd.exists(f"/units/{u.owner}/{u.owner}_unit.bp"):
            groups[u.owner].append(u)
    for owner_id, users in sorted(groups.items()):
        owner = gd.unit(owner_id)
        if any(not gd.exists(p) for p in owner.textures.values()) or owner.owner != owner.id:
            print(f"{owner_id} owner skipped (textures missing or borrowed)", flush=True)
            continue
        orig = original_size(gd, owner)
        users = [u for u in users if sizes(u, a)[0] > orig]
        if not users:
            continue
        need = max(sizes(u, a)[0] for u in users)
        mod = mod_for(owner, a)
        hd = os.path.join(a.mods, mod, "units", owner_id, f"{owner_id}_Albedo.dds")
        if a.force or not os.path.exists(hd) or max(dds_size(open(hd, "rb").read(20))) < need:
            own_bp = os.path.join(a.mods, mod, "units", owner_id, f"{owner_id}_unit.bp")
            # the owner gets its own blueprint only when it needs HD textures itself
            write_bp = os.path.exists(own_bp) or orig < sizes(owner, a)[0]
            if a.dry_run:
                print(f"{owner_id} build {orig} -> {need} for its borrowers", flush=True)
            else:
                out, dt = build_one(gd, owner, models, a, need, need, mod, write_bp)
                print(f"{owner_id} ok {mod} {need} for its borrowers ({dt:.0f}s)", flush=True)
        if not a.keep_work and not a.dry_run:
            hdunit.clean(owner, a.work)
        for u in users:
            if not a.dry_run:
                # a unit with no faction letter goes in its owner's mod
                hdunit.write_merge_bp(a.mods, mod_for(u if u.faction else owner, a), u.id, (mod, owner_id))
            print(f"{u.id} -> {owner_id}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("targets", nargs="+", metavar="target")
    config.add_args(ap)
    g = ap.add_argument_group("sizes")
    g.add_argument("--t1-size", type=int, default=DEFAULT_SIZES.t1_size)
    g.add_argument("--t2-size", type=int, default=DEFAULT_SIZES.t2_size, help="T2, T3, experimentals, ACUs")
    g.add_argument("--big-size", type=int, default=DEFAULT_SIZES.big_size, help=".bc7.dds size for large experimentals")
    g.add_argument("--big-length", type=float, default=DEFAULT_SIZES.big_length, help="experimentals this long (largest of SizeX/Y/Z) or more are large")
    g.add_argument("--size", type=int, help="force this DXT size for every unit")
    g.add_argument("--bc7-size", type=int, help="force this BC7 size for every unit")
    ap.add_argument("--format", choices=["both", "dxt", "bc7"], default="both", help="both: X.dds DXT + X.bc7.dds BC7")
    ap.add_argument("--civilians", action="store_true", help="include civilian and operation units in faction targets")
    ap.add_argument("--mod", help="put every unit in this mod instead of its faction's")
    ap.add_argument("--force", action="store_true", help="rebuild units already built")
    ap.add_argument("--no-borrowers", action="store_true", help="skip the borrowers step")
    ap.add_argument("--keep-work", action="store_true", help="keep the upscaled channels in the work folder")
    ap.add_argument("--dry-run", action="store_true", help="print the plan only")
    ap.add_argument("--device", default="auto", help="torch device: auto, cuda, mps or cpu")
    ap.add_argument("--tile", type=int, default=256, help="upscale tile size (lower it if out of memory)")
    a = ap.parse_args()
    config.resolve(a)

    gd = GameData(a.faf, a.fa)
    ids = []
    for t in a.targets:
        t = t.lower()
        if t == "all" or t in MOD_NAMES:
            letters = [k for k, v in FACTIONS.items() if t in ("all", v)]
            # civilian (xxC) and operation (xxO) units only with --civilians
            ids += [u for u in gd.units() if u[1:2] in letters and (a.civilians or u[2:3] not in "CO")]
        elif gd.exists(f"/units/{t}/{t}_unit.bp"):
            ids.append(t.upper())
        else:
            ap.error(f"unknown faction or unit: {t}")
    units = [gd.unit(u) for u in dict.fromkeys(ids)]
    models = None if a.dry_run else hdunit.Models(a.weights, a.device, a.tile)

    # owners of borrowed textures keep their upscaled channels until the borrowers step
    owners = {u.owner for u in units if u.owner and u.owner != u.id}
    done = failed = 0
    for info in units:
        action, detail = plan(gd, info, a)
        if action != "build" or a.dry_run:
            print(f"{info.id} {action}: {detail}", flush=True)
            continue
        size, bc7 = sizes(info, a)
        mod = mod_for(info, a)
        try:
            out, dt = build_one(gd, info, models, a, size, bc7, mod, keep=info.id in owners and not a.no_borrowers)
            print(f"{info.id} ok {mod} {detail} ({dt:.0f}s): " + "; ".join(out), flush=True)
            done += 1
        except Exception as e:  # keep going: one broken unit shouldn't stop a batch
            print(f"{info.id} FAILED: {e!r}", flush=True)
            failed += 1
    if not a.no_borrowers:
        borrowers(gd, units, models, a)
    print(f"built {done}, failed {failed}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
