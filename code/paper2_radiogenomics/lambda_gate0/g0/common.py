"""Paths, configuration, hashing and small helpers of the Gate 0 kit.

Environment (set by remote/pipeline.sh; on the Mac by mac/setup_mac_env.sh):
  G0_BASE     folder holding data/ and inputs/ (Lambda: ~/amel-filesystem/paper2/gate0)
  G0_RUN      run folder (outputs/ is written there)
  G0_PROJECT  the paper2_radiogenomics project (its src/ is imported: labels, regions, splits, clinical)
  G0_JOBS     number of worker processes (default: all cores)
"""
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

import yaml

KIT = Path(__file__).resolve().parents[1]
BASE = Path(os.environ.get("G0_BASE", Path.home() / "amel-filesystem/paper2/gate0")).expanduser()
RUN = Path(os.environ.get("G0_RUN", BASE / "runs/local")).expanduser()
OUT = RUN / "outputs"
DATA = BASE / "data"
INPUTS = BASE / "inputs"
DC = INPUTS / "datacheck"                      # data verification of 2026-11-27 (frozen split, tables)
FROZEN = DC / "frozen/work"                    # split v1 (read-only)
PROJECT = Path(os.environ.get("G0_PROJECT", KIT.parent)).expanduser()
sys.path.insert(0, str(PROJECT / "src"))
JOBS = int(os.environ.get("G0_JOBS", os.cpu_count() or 4))
ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"


def cfg(name):
    return yaml.safe_load((KIT / "configs" / name).read_text())


def cfg_hash(*names):
    h = hashlib.sha256()
    for n in names:
        h.update((KIT / "configs" / n).read_bytes())
    return h.hexdigest()[:16]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def out(*parts, dir=False):
    """path under outputs/; creates its parent folder (dir=True: creates the path itself as a folder).
    (Session 1 bug: a file name without a suffix, e.g. PDGM_SHA256SUMS, was created as a folder.)"""
    p = OUT.joinpath(*parts)
    (p if dir else p.parent).mkdir(parents=True, exist_ok=True)
    return p


def write_md(path, lines):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def md_table(df, floatfmt=3):
    if df is None or len(df) == 0:
        return ["(none)"]
    cols = list(df.columns)
    def f(v):
        if isinstance(v, float):
            return "" if v != v else f"{v:.{floatfmt}f}"
        return str(v)
    return ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)] + \
           ["| " + " | ".join(f(v) for v in r) + " |" for r in df.itertuples(index=False)]


def split_dir():
    """current split: outputs/split/CURRENT holds the folder (v1 = the frozen split, v2 = after the duplicate check)"""
    p = OUT / "split/CURRENT"
    return Path(p.read_text().strip()) if p.exists() else FROZEN


def code_files():
    """(name, path) of the files whose content defines the Gate 0 analysis (hash-locked before Part B). Names are
    relative to the kit / project, so the hash is the same on Lambda and on the Mac."""
    fs = [(f"kit/{p.relative_to(KIT)}", p) for p in sorted((KIT / "g0").glob("*.py")) + sorted((KIT / "configs").glob("*.yaml"))]
    fs += [(f"project/{p.relative_to(PROJECT)}", p) for p in sorted((PROJECT / "src/radiogenomics").glob("*.py"))]
    return fs


def code_sha256():
    """one SHA-256 over the name and content of every code file"""
    h = hashlib.sha256()
    for name, p in code_files():
        h.update(name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def read_json(p):
    return json.loads(Path(p).read_text())


def write_json(obj, p):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(obj, indent=1, default=str))
