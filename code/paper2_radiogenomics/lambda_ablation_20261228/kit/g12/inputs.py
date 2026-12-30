"""Inputs of the run (uploaded by mac/go_ablation.sh into G12_INPUTS; copied unchanged from the Gates 1-2 bundle by
mac/prepare_bundle_ablation.py):
  dev_scans.csv         development ALPTDG examinations: scan_id, patient_id, timepoint, fold, image and expert-mask
                        paths (relative to G12_DATA), label_map. No label, no held-out patient.
  labels_dev.csv        development ALPTDG patients only: idh, codel, provenance, idh_binary
  ages_dev.csv          age at each development examination (the only clinical model input)
  eligibility_dev.csv   development patients: folds_seen (BraTS 2024 fold models trained on one of their scans),
                        seg_eligible
  gate0_oof_alptdg.csv  Gate 0 out-of-fold predictions (radiomics / volumetric / age comparators), development
  splits_v2.json        the frozen split (SHA-256 checked); only the patient IDs of the held-out set are read, to
                        refuse them
Every loader refuses a held-out or unknown patient (FatalError)."""
import os

import numpy as np
import pandas as pd

from .common import FatalError, cfg, inputs_dir, read_json, rehearsal, sha256


def split():
    p = inputs_dir() / "splits_v2.json"
    if not p.exists():
        raise FatalError(f"missing {p}")
    got = sha256(p)
    if got != cfg()["split_sha256"]:
        raise FatalError(f"split SHA-256 {got} != frozen split v2 {cfg()['split_sha256']}")
    sp = read_json(p)
    fold_of = {pid: k for k, f in enumerate(sp["folds"]) for pid in f}
    return fold_of, set(sp["heldout"])


def subset():
    """rehearsal only: G12_PATIENTS=PID0595,PID0596,... restricts every table to these patients"""
    s = os.environ.get("G12_PATIENTS")
    if s and not rehearsal():
        raise FatalError("G12_PATIENTS is set outside a rehearsal")
    return set(s.split(",")) if s else None


def _check(df, what, fold_of, held):
    bad_h = set(df.patient_id) & held
    if bad_h:
        raise FatalError(f"{what}: {len(bad_h)} held-out patients present")
    unk = set(df.patient_id) - set(fold_of)
    if unk:
        raise FatalError(f"{what}: {len(unk)} patients not in the development folds")


def scans():
    fold_of, held = split()
    d = pd.read_csv(inputs_dir() / "dev_scans.csv", dtype={"timepoint": float})
    _check(d, "dev_scans.csv", fold_of, held)
    if (d.patient_id.map(fold_of) != d.fold).any():
        raise FatalError("dev_scans.csv: fold differs from splits_v2.json")
    a = pd.read_csv(inputs_dir() / "ages_dev.csv")
    d = d.merge(a[["scan_id", "age"]], on="scan_id", how="left")
    s = subset()
    if s:
        d = d[d.patient_id.isin(s)]
    return d.reset_index(drop=True)


def labels_table():
    fold_of, held = split()
    L = pd.read_csv(inputs_dir() / "labels_dev.csv")
    _check(L, "labels_dev.csv", fold_of, held)
    s = subset()
    if s:
        L = L[L.patient_id.isin(s)]
    return L.reset_index(drop=True)


def labels(mode="true", perm_seed=None):
    """{patient_id: (class, allowed)} for data.ScanSet. mode 'shuffled': the (class, allowed) tuples permuted across
    the development patients (patient level) with perm_seed."""
    from radiogenomics.labels import subtype
    L = labels_table()
    out = {}
    for r in L.itertuples():
        idh = r.idh if isinstance(r.idh, str) and r.idh else None
        cod = r.codel if isinstance(r.codel, str) and r.codel else None
        cls, allowed = subtype(idh, cod)
        if cls is not None:
            out[r.patient_id] = (cls, np.asarray(allowed, np.float32))
    if mode == "shuffled":
        pids = sorted(out)
        vals = [out[p] for p in pids]
        perm = np.random.default_rng(perm_seed).permutation(len(pids))
        out = {p: vals[j] for p, j in zip(pids, perm)}
    elif mode != "true":
        raise FatalError(f"label mode {mode}")
    return out


def idh_binary(lab):
    """{patient: 0/1} from a labels() dictionary (class 0 = IDH-wildtype)"""
    return {p: int(v[0] != 0) for p, v in lab.items()}


def eligibility():
    fold_of, held = split()
    E = pd.read_csv(inputs_dir() / "eligibility_dev.csv")
    _check(E, "eligibility_dev.csv", fold_of, held)
    s = subset()
    if s:
        E = E[E.patient_id.isin(s)]
    return E.reset_index(drop=True)


def mask_source(folds_seen):
    """the fold model that never saw the patient: first clean fold; 'M1' (ensemble) if no fold saw them"""
    seen = set() if folds_seen in (None, "", "none") or (isinstance(folds_seen, float) and np.isnan(folds_seen)) \
        else {int(x.strip().lstrip("f")) for x in str(folds_seen).split(",")}
    clean = [k for k in range(5) if k not in seen]
    if not clean:
        return None
    return "M1" if len(clean) == 5 else f"M2:{clean[0]}"


def gate0_oof():
    fold_of, held = split()
    G = pd.read_csv(inputs_dir() / "gate0_oof_alptdg.csv")
    _check(G, "gate0_oof_alptdg.csv", fold_of, held)
    return G
