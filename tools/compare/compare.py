"""Before/after comparison sheets rendered with rts-core-engine.

For each unit: 2 headings x (original | HD), army red, each tile a
1920x1080 render framed on the unit's mesh bounds, joined into one 4K sheet
at <previews>/<faction>/<UNIT>.png.

usage: compare.py [options] <UNIT> [<UNIT> ...]          renders + sheet
       compare.py --sheet-only <UNIT> ...                 sheet from existing renders

Needs an rts-core-engine build (--engine) and the generated mods (--mods,
a folder named "mods": the engine is given its parent as --vault). The shot
spots default to Seton's Clutch (SCMP_009); for another map pass --map with
--land-spot / --water-spot / --water-height.
"""
import argparse
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import build  # noqa: E402
import config  # noqa: E402
import framing  # noqa: E402
import hdunit  # noqa: E402
from gamedata import GameData  # noqa: E402

W, H, BAR = 1920, 1164, 84  # BAR: the engine's status bar, cropped off
HEADINGS = (45, 225)
TICKS, SPEED = 240, 3
MAX_ZOOM = 1858.0
FONTS = ("/System/Library/Fonts/Helvetica.ttc", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf")


def font(size):
    for f in FONTS:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def run_engine(a, args, log):
    cmd = [a.engine, "--no-audio", "--no-ai", "--no-record", "--map", a.map, "--log", log] + args
    subprocess.run(cmd, cwd=a.engine_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)


def terrain(a):
    """Terrain heights around the spots, probed once per map with the engine."""
    tag = os.path.basename(a.map).replace("_scenario.lua", "")
    path = os.path.join(a.shots, f"terrain_{tag}.log")
    if not os.path.exists(path) or "TROW " not in open(path, errors="replace").read():
        spots = ", ".join(f"{{ {x}, {z} }}" for x, z in (a.land_spot, a.water_spot))
        script = os.path.join(a.shots, "terrain.lua")
        with open(script, "w") as f:
            f.write(f"""ForkThread(function()
    WaitTicks(1)
    for _, c in {{ {spots} }} do
        for dz = -60, 60, 2 do
            local row = {{}}
            for dx = -60, 60, 2 do table.insert(row, string.format('%.2f', GetTerrainHeight(c[1] + dx, c[2] + dz))) end
            LOG('TROW ' .. c[1] .. ' ' .. c[2] .. ' ' .. dz .. ' ' .. table.concat(row, ' '))
        end
    end
end)
""")
        run_engine(a, ["--headless", "--ticks", "5", "--script", script], path)
    return framing.Terrain(path)


def shoot(a, gd, ter, info, state, hdg):
    unit = info.id
    layer = info.layer
    air = layer == "air"
    x, z = a.water_spot if layer == "water" else a.land_spot
    y = a.water_height if layer == "water" else ter(x, z) + info.elevation  # air and hover at their elevation
    pitch = a.pitch
    corners = framing.place(framing.mesh_points(gd, info), (x, y, z), math.radians(hdg))
    # what's under the ground or the water isn't seen
    corners = corners[corners[:, 1] >= max(ter(x, z), a.water_height) - 0.05]
    fill = a.fill or (0.8 if air else 0.85)
    # the camera rests on the first surface along its view line, terrain or water
    surf = lambda px, pz: max(ter(px, pz), a.water_height)  # noqa: E731
    tx, tz, zoom, _ = framing.frame(corners, pitch, W / H, (H - BAR) / H, fill, surf, (x, z), MAX_ZOOM)
    tag = f"{unit}_{state}_{hdg}"
    lua = f"""
ForkThread(function()
    SetArmyColor('ARMY_1', 232, 10, 10)
    WaitTicks(2)
    -- placed 2 ticks before the shot (the sim stops at the screenshot tick), so it can't move
    -- (ships early: they settle to their waterline, and subs need to surface)
    while GetGameTick() < {2 if layer == "water" else TICKS - 2} do WaitTicks(1) end
    local u = CreateUnitHPR('{unit.lower()}', 'ARMY_1', {x}, {y:.3f}, {z}, 0, math.rad({hdg}), 0)
    pcall(function() u:DisableShield() end)
    pcall(function() u:SetImmobile(true) end)
    if u:GetCurrentLayer() == 'Sub' then IssueDive({{u}}) end
end)
"""
    script = os.path.join(a.shots, f"{unit}_{hdg}.lua")
    with open(script, "w") as f:
        f.write(lua)
    ui = (
        "ConExecute('ui_RenderUnitBars false') ConExecute('cam_NearZoom 1') "
        + (f"ConExecute('eng_GraphicsLook {a.look}') " if a.look else "")
        + "import('/lua/ui/game/gamemain.lua').HideGameUI('on') "
        f"ForkThread(function() WaitSeconds(0.5) GetCamera('WorldCamera'):SnapTo(Vector({tx:.3f}, {surf(tx, tz):.3f}, {tz:.3f}), "
        f"{{0, {pitch}, 0}}, {zoom:.3f}) LOG('SNAP' .. 'PED_OK') end)"
    )
    args = ["--player", "1", "--script", script, "--window-size", f"{W}x{H}", "--camera", f"{x},{z},30",
            "--ui-lua", ui, "--screenshot", os.path.join(a.shots, f"{tag}.png"),
            "--screenshot-tick", str(TICKS), "--speed", str(SPEED)]
    if state == "after":
        mod = a.mod or build.MOD_NAMES[info.faction]
        args += ["--vault", os.path.dirname(a.mods), "--mod", hdunit.mod_uid(mod)]
    log = os.path.join(a.shots, f"{tag}.log")
    for attempt in range(4):
        run_engine(a, args, log)
        # the shot only counts if the camera had snapped (startup is slower under load)
        if os.path.exists(log) and "SNAPPED_OK" in open(log, errors="replace").read():
            return
        print(unit, state, hdg, "retry", attempt + 1, flush=True)


def sheet(a, info):
    unit = info.id
    size, bc7 = build.sizes(info, build.DEFAULT_SIZES)
    tw, th = W, H - BAR
    out = Image.new("RGB", (2 * tw, 2 * th))
    d = ImageDraw.Draw(out)
    f = font(44)
    for r, hdg in enumerate(HEADINGS):
        for c, state in enumerate(("before", "after")):
            im = Image.open(os.path.join(a.shots, f"{unit}_{state}_{hdg}.png")).convert("RGB").crop((0, 0, tw, th))
            out.paste(im, (c * tw, r * th))
            label = f"{unit}  {('ORIGINAL', f'HD {bc7}')[c]}"
            lx, ly = c * tw + 24, r * th + 20
            d.rectangle((lx - 12, ly - 8, lx + d.textlength(label, font=f) + 12, ly + 56), fill=(0, 0, 0))
            d.text((lx, ly), label, fill=(240, 240, 240), font=f)
    d.line([(tw, 0), (tw, 2 * th)], fill=(0, 0, 0), width=4)
    d.line([(0, th), (2 * tw, th)], fill=(0, 0, 0), width=4)
    dst = os.path.join(a.previews, info.faction or "other")
    os.makedirs(dst, exist_ok=True)
    out.save(os.path.join(dst, f"{unit}.png"))
    return os.path.join(dst, f"{unit}.png")


def spot(s):
    x, z = s.split(",")
    return float(x), float(z)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("units", nargs="+", metavar="UNIT")
    config.add_args(ap, ["fa", "faf", "mods", "previews", "work"])
    ap.add_argument("--engine", help="rts-core-engine binary [env HDTEX_ENGINE, config engine]")
    ap.add_argument("--engine-dir", help="working folder for the engine (default: the checkout holding target/)")
    ap.add_argument("--shots", help="folder for single renders (default: <work>/shots)")
    ap.add_argument("--mod", help="the mod holding the HD textures (default: the unit's faction mod)")
    ap.add_argument("--map", default="/maps/SCMP_009/SCMP_009_scenario.lua")
    ap.add_argument("--land-spot", type=spot, default=(697, 346), help="x,z for land and air units")
    ap.add_argument("--water-spot", type=spot, default=(748, 430), help="x,z for naval units")
    ap.add_argument("--water-height", type=float, default=17.5)
    ap.add_argument("--pitch", type=float, default=0.55, help="camera pitch (radians)")
    ap.add_argument("--fill", type=float, help="fraction of the frame the unit fills (default 0.85, air 0.8)")
    ap.add_argument("--look", choices=["auto", "classic", "faf", "loud"],
                    help="the engine's shading: classic is the original game's, faf FAF's (default: the engine's own choice, by the game data)")
    ap.add_argument("--sheet-only", action="store_true")
    a = ap.parse_args()
    config.resolve(a, ["fa", "faf", "mods", "previews", "work"], extra=["engine"])
    if not a.sheet_only and not (a.engine and os.path.exists(a.engine)):
        ap.error("--engine: an rts-core-engine binary is needed")
    if a.engine and not a.engine_dir:
        p = a.engine.replace(os.sep, "/")
        a.engine_dir = p.split("/target/")[0] if "/target/" in p else os.path.dirname(a.engine)
    a.shots = a.shots or os.path.join(a.work, "shots")
    os.makedirs(a.shots, exist_ok=True)

    gd = GameData(a.faf, a.fa)
    ter = None if a.sheet_only else terrain(a)
    for u in a.units:
        info = gd.unit(u)
        if not a.sheet_only:
            for hdg in HEADINGS:
                for state in ("before", "after"):
                    shoot(a, gd, ter, info, state, hdg)
        print(info.id, sheet(a, info), flush=True)


if __name__ == "__main__":
    main()
