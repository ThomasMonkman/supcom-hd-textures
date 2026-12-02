"""Locations, from (highest first): command-line flags, HDTEX_* environment
variables, config.toml in the repo root, then defaults relative to the repo.
Relative paths in config.toml are relative to the repo root."""
import os
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# key: (help, default relative to the repo or None)
SETTINGS = {
    "fa": ("Forged Alliance install folder, its gamedata/ folder, or an unpacked gamedata folder", None),
    "faf": ("optional FAF data overriding the base game: a FAForever/fa checkout or a FAF gamedata folder (.nx2)", None),
    "weights": ("folder holding the model weights", "weights"),
    "work": ("scratch folder for intermediate images", "work"),
    "mods": ("output folder for the generated mods", "mods"),
    "previews": ("output folder for full-size PNG copies and comparison sheets", "previews"),
}


def _file(path):
    if path and os.path.exists(path):
        with open(path, "rb") as f:
            return tomllib.load(f)
    return {}


def add_args(ap, keys=SETTINGS):
    ap.add_argument("--config", help="config file (default: config.toml in the repo root)")
    for k in keys:
        ap.add_argument(f"--{k}", help=f"{SETTINGS[k][0]} [env HDTEX_{k.upper()}]")


def resolve(args, keys=SETTINGS, extra=None):
    """Fill args.<key> for every setting; returns the config file's table."""
    cfg = _file(args.config or os.path.join(REPO, "config.toml"))
    base = os.path.dirname(os.path.abspath(args.config)) if args.config else REPO
    for k in list(keys) + list(extra or []):
        v = getattr(args, k, None) or os.environ.get(f"HDTEX_{k.upper()}")
        if not v and cfg.get(k):
            v = cfg[k] if os.path.isabs(os.path.expanduser(cfg[k])) else os.path.join(base, cfg[k])
        if not v and k in SETTINGS and SETTINGS[k][1]:
            v = os.path.join(REPO, SETTINGS[k][1])
        setattr(args, k, os.path.abspath(os.path.expanduser(v)) if v else None)
    return cfg
