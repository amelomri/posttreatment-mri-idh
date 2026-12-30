"""The examinations of Phase A (inputs_final/final_scans.csv, built on the Mac by mac/prepare_final_bundle.py) and the
development reference of A0 (inputs_final/a0_scans.csv). No label column is accepted.

final_scans.csv: one row per examination
  scan_id, patient_id, cohort, set (alptdg_heldout | pdgm_pair | ucsd), visit, root (gate0 | ucsd),
  t1n, t1c, t2w, t2f, expert_mask (relative to the root), label_map, eligible_source (M2:k | M1 | empty),
  strict_clean
ages_final.csv: scan_id, age (from LOCKED_heldout_age.parquet scan_id + age and UCSD_age_only.csv)
Every ALPTDG / PDGM patient must be in the held-out list of the frozen split v2 and in no development fold; every UCSD
patient must be absent from the split. Any other case stops the run."""
import numpy as np
import pandas as pd

from .common import FatalError, cfg, env_path, inputs, read_json, rehearsal, sha256

COLUMNS = ["scan_id", "patient_id", "cohort", "set", "visit", "root", "t1n", "t1c", "t2w", "t2f", "expert_mask",
           "label_map", "eligible_source", "strict_clean"]
LABEL_WORDS = ("idh", "codel", "1p19q", "mgmt", "diagnosis", "grade", "subtype", "survival", "os_days", "dead")
SETS = ("alptdg_heldout", "pdgm_pair", "ucsd")


def split():
    p = inputs() / "splits_v2.json"
    if sha256(p) != cfg()["frozen"]["split_sha256"]:
        raise FatalError("splits_v2.json differs from the frozen split v2")
    sp = read_json(p)
    return {pid: k for k, f in enumerate(sp["folds"]) for pid in f}, set(sp["heldout"])


def _no_labels(df, what):
    bad = [c for c in df.columns if any(w in c.lower() for w in LABEL_WORDS)]
    if bad:
        raise FatalError(f"{what}: label-like columns {bad}: refused")


def final_scans(sets=SETS):
    fold_of, held = split()
    S = pd.read_csv(inputs() / "final_scans.csv", dtype={"eligible_source": str, "label_map": str})
    _no_labels(S, "final_scans.csv")
    if list(S.columns) != COLUMNS:
        raise FatalError(f"final_scans.csv columns {list(S.columns)} != {COLUMNS}")
    if S.scan_id.duplicated().any():
        raise FatalError("final_scans.csv: duplicated scan_id")
    if not rehearsal():
        nu = S[S.set != "ucsd"]
        dev = set(nu.patient_id) & set(fold_of)
        if dev:
            raise FatalError(f"final_scans.csv: {len(dev)} development patients")
        if not set(nu.patient_id) <= held:
            raise FatalError("final_scans.csv: ALPTDG / PDGM patients outside the held-out set")
        u = S[S.set == "ucsd"]
        if (set(u.patient_id) & (set(fold_of) | held)) or not u.patient_id.str.startswith("UCSD-PTGBM-").all():
            raise FatalError("final_scans.csv: UCSD rows with non-UCSD patients")
    A = pd.read_csv(inputs() / "ages_final.csv")
    if list(A.columns) != ["scan_id", "age"]:
        raise FatalError(f"ages_final.csv columns {list(A.columns)}")
    S = S.merge(A, on="scan_id", how="left")
    S["eligible_source"] = S.eligible_source.fillna("").replace("nan", "")
    return S[S.set.isin(sets)].reset_index(drop=True)


def root(r):
    return env_path("FIN_DATA") if r["root"] == "gate0" else env_path("FIN_UCSD")


def abs_row(r):
    """paths made absolute (the format of g12.dataset._abs_row: brain mask None = non-zero voxels)"""
    d = dict(r)
    base = root(r)
    for k in ("t1n", "t1c", "t2w", "t2f", "expert_mask"):
        if not isinstance(d[k], str) or not d[k]:
            raise FatalError(f"{r['scan_id']}: path {k} empty (UCSD paths not filled in?)")
        d[k] = str(base / d[k])
    d["brain_mask"] = None
    return d


def a0_scans():
    """development examinations of the A0 patients (paths relative to FIN_DATA; must be development patients)"""
    fold_of, held = split()
    S = pd.read_csv(inputs() / "a0_scans.csv")
    _no_labels(S, "a0_scans.csv")
    if set(S.patient_id) & held or not set(S.patient_id) <= set(fold_of):
        raise FatalError("a0_scans.csv: A0 patients must be development patients")
    if (S.patient_id.map(fold_of) != S.fold).any():
        raise FatalError("a0_scans.csv: fold differs from the split")
    return S


def finite(x):
    try:
        return np.isfinite(float(x))
    except (TypeError, ValueError):
        return False
