"""Read-only access to Forged Alliance game data and unit blueprints.

Sources are searched in priority order (FAF first, then the base game). Each
source may be:
  - a Forged Alliance install folder (its gamedata/ is used),
  - a gamedata folder holding .scd / .nx2 archives (plain zips),
  - a folder with loose unpacked units/ and meshes/ folders (an unpacked
    gamedata folder, or a git checkout of FAForever/fa),
  - a single .scd / .nx2 / .zip archive.
All lookups are case-insensitive: paths in the archives vary in case.
"""
import io
import os
import re
import zipfile

ARCHIVE_EXTS = (".scd", ".nx2", ".zip")
PREFIXES = ("units", "meshes")  # the top-level folders indexed
KINDS = {"Albedo": "AlbedoName", "SpecTeam": "SpecularName", "NormalsTS": "NormalsName"}
FACTIONS = {"E": "uef", "A": "aeon", "R": "cybran", "S": "seraphim"}


class GameData:
    def __init__(self, *sources):
        """sources: paths in priority order (highest first); None is skipped."""
        self.index = {}  # "/units/ual0201/ual0201_albedo.dds" -> (kind, where, name)
        self.zips = {}
        self.sources = [s for s in sources if s]
        if not self.sources:
            raise ValueError("no game data: pass --fa (and optionally --faf)")
        for s in self.sources:
            if not os.path.exists(s):
                raise FileNotFoundError(f"game data not found: {s}")
            self._add_source(s)
        if not any(k.startswith("/units/") for k in self.index):
            raise FileNotFoundError(f"no units/ found in {', '.join(self.sources)}")

    def _put(self, key, entry):
        self.index.setdefault("/" + key.lstrip("/").lower(), entry)

    def _add_source(self, path):
        if os.path.isfile(path):
            self._add_archive(path)
            return
        if os.path.isdir(os.path.join(path, "gamedata")):
            path = os.path.join(path, "gamedata")  # an install folder
        entries = sorted(os.listdir(path))
        # loose folders first, then archives
        for e in entries:
            full = os.path.join(path, e)
            if os.path.isdir(full) and e.lower() in PREFIXES:
                for root, _, files in os.walk(full):
                    for f in files:
                        p = os.path.join(root, f)
                        self._put(os.path.relpath(p, path).replace(os.sep, "/"), ("file", p, None))
        for e in entries:
            full = os.path.join(path, e)
            if os.path.isfile(full) and e.lower().endswith(ARCHIVE_EXTS) and zipfile.is_zipfile(full):
                self._add_archive(full)

    def _add_archive(self, path):
        z = zipfile.ZipFile(path)
        self.zips[path] = z
        for info in z.infolist():
            name = info.filename.replace("\\", "/").lstrip("/")
            if info.is_dir() or name.split("/", 1)[0].lower() not in PREFIXES:
                continue
            self._put(name, ("zip", path, info.filename))

    def find(self, path):
        return self.index.get("/" + path.replace("\\", "/").lstrip("/").lower())

    def exists(self, path):
        return self.find(path) is not None

    def read(self, path):
        e = self.find(path)
        if e is None:
            raise FileNotFoundError(path)
        kind, where, name = e
        if kind == "file":
            with open(where, "rb") as f:
                return f.read()
        return self.zips[where].read(name)

    def describe(self, path):
        """Where a file comes from, for logs (archive or file name only)."""
        kind, where, _ = self.find(path)
        return os.path.basename(where) if kind == "zip" else "loose"

    def open_image(self, path):
        from PIL import Image
        return Image.open(io.BytesIO(self.read(path)))

    def units(self):
        """Unit ids (upper case) that have a blueprint."""
        out = set()
        for k in self.index:
            p = k.split("/")
            if len(p) == 4 and p[1] == "units" and p[3] == f"{p[2]}_unit.bp":
                out.add(p[2].upper())
        return sorted(out)

    def unit(self, uid):
        return UnitInfo(self, uid.upper())


def dds_size(data):
    """(width, height) from a DDS header."""
    h, w = int.from_bytes(data[12:16], "little"), int.from_bytes(data[16:20], "little")
    return w, h


class UnitInfo:
    """What the pipeline needs from a unit blueprint."""

    def __init__(self, gd, uid):
        self.id = uid
        self.dir = f"/units/{uid.lower()}"
        self.bp = parse_blueprint(gd.read(f"{self.dir}/{uid}_unit.bp").decode("latin-1"))
        cats = [c for c in as_list(self.bp.get("Categories")) if isinstance(c, str)]
        self.tech = next((t for t in ("EXPERIMENTAL", "COMMAND", "TECH3", "TECH2", "TECH1") if t in cats), None)
        self.size = tuple(float(self.bp.get(k) or 1) for k in ("SizeX", "SizeY", "SizeZ"))
        display = self.bp.get("Display") or {}
        self.scale = float(display.get("UniformScale") or 1)
        lods = as_list((display.get("Mesh") or {}).get("LODs"))
        lod0 = lods[0] if lods and isinstance(lods[0], dict) else {}
        self.mesh = self._resolve(lod0.get("MeshName"), f"{uid}_lod0.scm")
        self.textures = {k: self._resolve(lod0.get(field), f"{uid}_{k}.dds") for k, field in KINDS.items()}
        # every level of detail's technique (FAF's mesh.fx names)
        self.shaders = {l["ShaderName"] for l in lods if isinstance(l, dict) and isinstance(l.get("ShaderName"), str)}
        phys = self.bp.get("Physics") or {}
        caps = phys.get("BuildOnLayerCaps") or {}
        motion = phys.get("MotionType")
        if motion in ("RULEUMT_Water", "RULEUMT_SurfacingSub") or (caps.get("LAYER_Water") and not caps.get("LAYER_Land")):
            self.layer = "water"
        elif motion == "RULEUMT_Air":
            self.layer = "air"
        else:
            self.layer = "land"
        self.elevation = float(phys.get("Elevation") or 0)
        self.faction = FACTIONS.get(uid[1:2])

    def _resolve(self, name, default):
        """A blueprint texture/mesh name: absolute, or relative to the unit's folder."""
        if not isinstance(name, str) or not name:
            name = default
        return name.lower() if name.startswith("/") else f"{self.dir}/{name.lower()}"

    @property
    def owner(self):
        """The unit whose folder this unit's albedo lives in (itself, usually)."""
        p = self.textures["Albedo"].split("/")
        return p[2].upper() if len(p) == 4 and p[1] == "units" else None


# --- a tolerant reader for blueprint files (Lua table constructors) ---------

_TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<comment>--\[(?P<eq>=*)\[.*?\](?P=eq)\]|--[^\n]*|\#[^\n]*)
  | (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
  | (?P<lstr>\[(?P<eq2>=*)\[.*?\](?P=eq2)\])
  | (?P<num>0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>[{}\[\]=,;\-+*/.():<>~^%&|])
""", re.S | re.X)


def _tokens(src):
    pos = 0
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            pos += 1  # skip anything unexpected
            continue
        pos = m.end()
        k = m.lastgroup
        if k in ("ws", "comment"):
            continue
        if m.group("str") is not None:
            yield "str", _unescape(m.group("str")[1:-1])
        elif m.group("lstr") is not None:
            s = m.group("lstr")
            n = len(m.group("eq2"))
            yield "str", s[2 + n:-2 - n]
        elif m.group("num") is not None:
            t = m.group("num")
            yield "num", float(int(t, 16)) if t[:2].lower() == "0x" else float(t)
        elif m.group("name") is not None:
            yield "name", m.group("name")
        else:
            yield "op", m.group("op")


def _unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


class _Parser:
    def __init__(self, src):
        self.t = list(_tokens(src))
        self.i = 0

    def peek(self, o=0):
        j = self.i + o
        return self.t[j] if j < len(self.t) else (None, None)

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def table(self):
        # at "{"
        self.next()
        out, n = {}, 0
        while True:
            k, v = self.peek()
            if k is None:
                return out
            if (k, v) == ("op", "}"):
                self.next()
                return out
            if k == "op" and v in (",", ";"):
                self.next()
                continue
            if k == "name" and self.peek(1) == ("op", "="):
                self.i += 2
                out[v] = self.value()
            elif (k, v) == ("op", "["):
                self.next()
                key = self.value()
                if self.peek() == ("op", "]"):
                    self.next()
                if self.peek() == ("op", "="):
                    self.next()
                out[key] = self.value()
            else:
                n += 1
                out[n] = self.value()

    def value(self):
        k, v = self.peek()
        if (k, v) == ("op", "{"):
            val = self.table()
        elif k == "str":
            self.next()
            val = v
        elif k == "num":
            self.next()
            val = v
        elif (k, v) == ("op", "-") and self.peek(1)[0] == "num":
            self.next()
            val = -self.next()[1]
        elif k == "name":
            self.next()
            if v in ("true", "false", "nil"):
                val = {"true": True, "false": False, "nil": None}[v]
            elif self.peek() == ("op", "{"):
                val = self.table()  # Sound { ... } and the like: keep the table
            else:
                val = v
        else:
            self.next()
            val = None
        # skip the rest of an expression (concatenation, arithmetic): not needed here
        while self.peek()[0] is not None and self.peek() not in (("op", ","), ("op", ";"), ("op", "}")):
            if self.peek() == ("op", "{"):
                self.table()
            else:
                self.next()
        return val


def parse_blueprint(src):
    """The first `Name { ... }` table in a blueprint file, as nested dicts
    (positional entries under integer keys 1..n)."""
    p = _Parser(src)
    while p.peek()[0] is not None:
        if p.peek()[0] == "name" and p.peek(1) == ("op", "{"):
            p.next()
            return p.table()
        p.next()
    raise ValueError("no blueprint table found")


def as_list(t):
    if isinstance(t, dict):
        return [t[i] for i in sorted(k for k in t if isinstance(k, (int, float)))]
    return t if isinstance(t, list) else []
