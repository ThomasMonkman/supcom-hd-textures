"""Camera framing from a unit's mesh bounds, with rts-core-engine's camera model
(src/render/camera.rs: eye_distance, fov, half_tangents, view_proj)."""
import math
import os
import struct

import numpy as np

NEAR_FOV, FAR_FOV, MIN_ZOOM = 65.0, 60.0, 1.0
NEAR_PITCH, FAR_PITCH = 40.0, 89.9


def zoom_pitch(zoom, max_zoom=1858.0):
    frac = min(max((math.log(zoom) - math.log(MIN_ZOOM)) / (math.log(max_zoom) - math.log(MIN_ZOOM)), 0), 1)
    return math.radians(NEAR_PITCH + (FAR_PITCH - NEAR_PITCH) * frac)


def mesh_bounds(gd, info):
    """Bind-pose vertex positions of the unit's LOD0 mesh, scaled (n x 3)."""
    b = gd.read(info.mesh)
    vo, _, vc = struct.unpack_from("<3I", b, 16)
    v = np.frombuffer(b, np.uint8, vc * 68, vo).reshape(vc, 68)
    return v[:, :12].copy().view(np.float32).reshape(vc, 3) * info.scale


def mesh_points(gd, info, n=6000):
    pos = mesh_bounds(gd, info)
    if len(pos) > n:
        pos = pos[np.linspace(0, len(pos) - 1, n).astype(int)]
    return pos


class Terrain:
    """Terrain heights around the shot spots, from a log of TROW lines
    (compare.py writes it on first use)."""

    def __init__(self, path):
        self.g = {}
        for line in open(path):
            if "TROW " not in line:
                continue
            p = line.split("TROW ", 1)[1].split()
            p.insert(0, "TROW")
            cx, cz, dz = int(p[1]), int(p[2]), int(p[3])
            for i, h in enumerate(p[4:]):
                self.g[(cx - 60 + 2 * i, cz + dz)] = float(h)

    def at(self, x, z):
        k = min(self.g, key=lambda q: (q[0] - x) ** 2 + (q[1] - z) ** 2)
        return self.g[k]

    def __call__(self, x, z):
        """Bilinear over the 2-unit samples."""
        x0, z0 = math.floor(x / 2) * 2, math.floor(z / 2) * 2
        fx, fz = (x - x0) / 2, (z - z0) / 2
        g = self.g
        try:
            h = (g[(x0, z0)] * (1 - fx) * (1 - fz) + g[(x0 + 2, z0)] * fx * (1 - fz)
                 + g[(x0, z0 + 2)] * (1 - fx) * fz + g[(x0 + 2, z0 + 2)] * fx * fz)
        except KeyError:
            h = self.at(x, z)
        return h


def ground_hit(eye, f, terrain):
    """Distance along the ray eye + f*t where it meets the terrain."""
    lo, hi = 0.0, 2000.0
    for _ in range(60):
        mid = (lo + hi) / 2
        p = eye + f * mid
        if p[1] > terrain(p[0], p[2]):
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def frame(corners, pitch, aspect, crop_frac, fill, terrain, start, max_zoom, want=None):
    """Ground target (x, z) and zoom for SnapTo so the corners fill the top
    crop_frac of the view: fit an eye to the box, then find where its view
    ray meets the ground (the engine aims at the terrain under the target)."""
    c = corners.mean(0)
    D = 3 * np.ptp(corners, 0).max() + 1
    a = b = 0.0
    yc = 1 - crop_frac
    zoom = 10.0
    for _ in range(200):
        frac = min(max((math.log(max(zoom, MIN_ZOOM)) - math.log(MIN_ZOOM)) / (math.log(max_zoom) - math.log(MIN_ZOOM)), 0), 1)
        t = math.tan(math.radians(NEAR_FOV + (FAR_FOV - NEAR_FOV) * frac) / 2)
        tw, th = (t, t / aspect) if aspect >= 1 else (t * aspect, t)
        if os.environ.get("ZOOMPITCH", "0") == "1":
            pitch = zoom_pitch(zoom, max_zoom)
        f = np.array([0.0, -math.sin(pitch), math.cos(pitch)])  # heading 0
        r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r)
        u = np.cross(r, f)
        eye = c - f * D + r * a + u * b
        rel = corners - eye
        dep = rel @ f
        nx, ny = (rel @ r) / dep / tw, (rel @ u) / dep / th
        if want is not None:
            # measured: the silhouette is this box's NDC rect mapped by
            # want = (kx, ky, dx, dy): scale about its centre, then shift
            kx, ky, dx, dy = want
            mx, my = (nx.min() + nx.max()) / 2, (ny.min() + ny.max()) / 2
            ex, ey = np.ptp(nx) * kx, np.ptp(ny) * ky
            mx, my = mx + dx * np.ptp(nx), my + dy * np.ptp(ny)
        else:
            ex, ey = np.ptp(nx), np.ptp(ny)
            mx, my = (nx.min() + nx.max()) / 2, (ny.min() + ny.max()) / 2
        s = max(ex / (2 * fill), ey / (2 * crop_frac * fill))
        cx, cy = mx, my - yc
        dm = dep.mean()
        a += 0.5 * cx * tw * dm
        b += 0.5 * cy * th * dm
        D *= s ** 0.3
        # the zoom this eye means: its distance to the ground along the view
        dist = ground_hit(eye, f, terrain)
        gx, gz = eye[0] + f[0] * dist, eye[2] + f[2] * dist
        zoom = 2 * dist * t
    eye = c - f * D + r * a + u * b
    dist = ground_hit(eye, f, terrain)
    gx, gz = eye[0] + f[0] * dist, eye[2] + f[2] * dist
    zoom = 2 * dist * t
    return gx, gz, zoom, (nx.min(), nx.max(), ny.min(), ny.max())


def place(c, pos, yaw):
    cs, sn = math.cos(yaw), math.sin(yaw)
    out = np.empty_like(c)
    out[:, 0] = c[:, 0] * cs + c[:, 2] * sn
    out[:, 2] = -c[:, 0] * sn + c[:, 2] * cs
    out[:, 1] = c[:, 1]
    return out + np.asarray(pos)
