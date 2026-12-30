"""Configuration files, NIfTI input/output and small file helpers."""
import copy
import hashlib
import json
import os
import re
from pathlib import Path

import nibabel as nib
import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]  # project folder


def config_path(name):
    """configs/<name>, or the file of the same name in PAPER2_CONFIG_DIR (local tests) if it exists there"""
    alt = os.environ.get("PAPER2_CONFIG_DIR")
    return Path(alt) / name if alt and (Path(alt) / name).exists() else ROOT / "configs" / name


def prereg_path():
    """PREREGISTRATION.md (PAPER2_PREREG: another copy, used by the laptop rehearsal on fake data only)"""
    return Path(os.environ.get("PAPER2_PREREG") or ROOT / "PREREGISTRATION.md")


def load_yaml(name):
    """configs/<name>. If the environment variable PAPER2_CONFIG_DIR is set (local test, tests/local/README.md), a
    file of the same name in that folder is used instead; files it does not contain come from configs/."""
    p = Path(name)
    if not p.is_absolute() and not p.exists():
        alt = os.environ.get("PAPER2_CONFIG_DIR")
        p = Path(alt) / p if alt and (Path(alt) / p).exists() else ROOT / "configs" / p
    return yaml.safe_load(p.read_text())


def _interpolate(obj, top):
    if isinstance(obj, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: str(top[m.group(1)]), obj)
    if isinstance(obj, dict):
        return {k: _interpolate(v, top) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_interpolate(v, top) for v in obj]
    return obj


def paths():
    """configs/paths.yaml with ${...} replaced and relative paths made absolute (relative to the project folder)"""
    raw = load_yaml("paths.yaml")
    if os.environ.get("PAPER2_DATA_ROOT"):   # laptop (laptop/README.md): data outside the Lambda filesystem
        raw["data_root"] = os.environ["PAPER2_DATA_ROOT"]
    cfg = _interpolate(raw, raw)

    def absolute(v):
        if isinstance(v, str) and ("/" in v) and not v.startswith("/"):
            return str(ROOT / v)
        if isinstance(v, dict):
            return {k: absolute(x) for k, x in v.items()}
        return v
    out = absolute(cfg)
    if os.environ.get("PAPER2_CACHE"):   # scripts/08_deep.sh LOCAL_CACHE=1: a copy of work/cache on the instance disk
        out["work"]["cache"] = os.environ["PAPER2_CACHE"]
    return out


def deep_update(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        out[k] = deep_update(out.get(k, {}), v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def model_config(variant):
    cfg = load_yaml("model.yaml")
    if variant not in cfg["variants"]:
        raise KeyError(f"unknown variant {variant}; known: {sorted(cfg['variants'])}")
    out = deep_update({k: v for k, v in cfg.items() if k != "variants"}, cfg["variants"][variant])
    out["variant"] = variant
    return out


def data_file(path):
    """manifest paths are stored relative to data_root (cohorts.py), so that the manifest, patient IDs and the frozen
    split made on one machine (laptop, Gate 0) are used unchanged on another (Lambda); absolute paths pass through"""
    if not isinstance(path, (str, Path)) or not str(path):
        return path
    p = Path(path)
    return str(p if p.is_absolute() else Path(paths()["data_root"]) / p)


def rel_to_data_root(path):
    """inverse of data_file for paths under data_root (others stay absolute)"""
    if not path:
        return path
    try:
        return str(Path(path).resolve().relative_to(Path(paths()["data_root"]).resolve()))
    except ValueError:
        return str(path)


def read_nifti(path, canonical=True):
    """array, affine, voxel size (mm); re-oriented to the closest canonical (RAS) orientation by default"""
    img = nib.load(data_file(path))
    if canonical:
        img = nib.as_closest_canonical(img)
    return np.asanyarray(img.dataobj), img.affine, tuple(float(z) for z in img.header.get_zooms()[:3])


def write_nifti(arr, affine, path, dtype=None):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(arr if dtype is None else arr.astype(dtype))
    nib.save(nib.Nifti1Image(arr, affine), str(path))


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def write_json(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1, default=str))


def read_json(path):
    return json.loads(Path(path).read_text())


def code_hash():
    """SHA-256 (first 16 hex digits) over src/, configs/ and scripts/: the code version of a run (the project is not
    a git repository). Stored in every run's config.json and every feature table's .json; freeze.py archives the
    files under this hash."""
    h = hashlib.sha256()
    for sub in ("src", "configs", "scripts"):
        for p in sorted((ROOT / sub).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                h.update(str(p.relative_to(ROOT)).encode())
                h.update(p.read_bytes())
    return h.hexdigest()[:16]


def require_heldout_unlocked(what):
    """The held-out patients stay locked during Phase 1 (PREREGISTRATION.md): predict.py and classical.py --heldout
    stop unless PAPER2_UNLOCK_HELDOUT=1, which only scripts/09_predict_evaluate.sh sets. Every access is logged in
    work/heldout_access.log (date, what)."""
    import datetime
    if os.environ.get("PAPER2_UNLOCK_HELDOUT") != "1":
        raise SystemExit(f"{what}: the held-out set is locked (Phase 1 uses the cross-validation folds only). It is "
                         "opened once, at the end, by scripts/09_predict_evaluate.sh (PAPER2_UNLOCK_HELDOUT=1).")
    log = Path(paths()["work"]["splits"]).with_name("heldout_access.log")
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\t{what}\n")
