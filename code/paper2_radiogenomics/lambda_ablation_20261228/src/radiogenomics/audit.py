"""Data audits of Phase 1 (PREREGISTRATION.md). Each subcommand prints a report, writes it to work/audit/<name>.txt
(+ CSV tables) and exits with code 1 on a hard failure.

  dups        after step 2, BEFORE the split (scripts/03_splits.sh): patients who may appear under two IDs (an unlinked
              UCSF-PDGM / UCSF-ALPTDG pair, or two IDs within one cohort). Clinical rule, checked on the 62 known
              links of the mapping sheet (on the real tables 30 of the 31 linked pairs with survival data pass it):
                same sex; same age at diagnosis (age at the scan minus the years since the first surgery, +-1.5 y);
                genotype not conflicting; both dead and the same survival from the first surgery/diagnosis (+-7 days:
                PDGM OS vs ALPTDG days from surgery to scan 1 + days from scan 1 to death; linked pairs differ by 0-4
                days). MGMT index and extent of resection are reported as support.
              Then an image check of each candidate: lesion position (expert-mask centroid in the brain box, RAS,
              0-1 per axis) compared with the known linked pairs (threshold = 90th percentile of their distances).
              Candidates passing it go to work/suspected_links.csv; step 3 keeps each such pair in one fold (they are
              not counted as paired patients). --no-images: every clinical candidate is kept (precaution).
  splits      after step 3: no patient (unified ID, raw cohort key, linked or suspected pair) in two of fold0-4 /
              heldout; class counts per fold and cohort (patients, scans) against configs/phase1.yaml; splits.json
              SHA-256 against PREREGISTRATION.md.
  provenance  after brats_overlap (step 5): patients by nnU-Net provenance status (clean / no clean fold /
              unverified) in the CV folds and the held-out set: the size of the clean RQ3 analysis.
  images      after step 5 (cache): different patients with identical images or identical expert-mask label counts.

Run:  python -m radiogenomics.audit dups|splits|provenance|images [--no-images] [--jobs 16]
"""
import argparse
import io
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd

from .io_utils import data_file, load_yaml, paths, prereg_path, read_json, sha256
from .splits import UnionFind

FOLDS = [f"fold{k}" for k in range(5)]


def _num(s):
    return pd.to_numeric(s, errors="coerce")


def _col(df, name):
    return df[name] if name in df.columns else pd.Series(np.nan, index=df.index)


def _sex(v):
    s = str(v).strip().upper()
    return s[0] if s[:1] in ("M", "F") else ""


def _eor(v):
    s = str(v).strip().upper()
    return "" if s in ("", "NAN", "NONE") else {"BIOPSY": "BX"}.get(s, s)


def patient_table(man):
    """one row per cohort:patient_key (first time point) with the fields of the duplicate rule"""
    m = man.copy()
    m["key"] = m.cohort + ":" + m.patient_key.astype(str)
    m["_tp"] = _num(m.timepoint).fillna(0)
    first = m.sort_values(["key", "_tp"]).groupby("key").first()
    t = pd.DataFrame(index=first.index)
    t["cohort"] = first.cohort
    t["sex"] = _col(first, "sex").map(_sex)
    t["age"] = _num(_col(first, "age"))
    t["idh"], t["codel"] = first.idh.fillna(""), first.codel.fillna("")
    t["mgmt_index"] = _num(_col(first, "mgmt_index"))
    t["eor"] = _col(first, "eor").map(_eor)
    days = _num(_col(first, "days_since_surgery"))
    t["yrs"] = (days / 365.25).fillna(0.0)                 # PDGM: pre-operative scan, 0 years since surgery
    death = _num(_col(first, "death_from_scan1"))
    os_d = _num(_col(first, "os_days")).where(_num(_col(first, "dead")) == 1)
    t["surv"] = os_d.fillna(days + death.abs())            # days from first surgery / diagnosis to death
    t["expert_mask"], t["t2f"] = first.expert_mask, first.t2f
    return t


def candidates(pt, sheet_uf, tol_days, tol_age):
    d = pt[pt.surv.notna() & (pt.sex != "") & pt.age.notna()].reset_index()
    X = d.merge(d, on="sex", suffixes=("_a", "_b"))
    X = X[X.key_a < X.key_b]
    X = X[(X.surv_a - X.surv_b).abs() <= tol_days]
    X = X[((X.age_a - X.yrs_a) - (X.age_b - X.yrs_b)).abs() <= tol_age]
    for g in ("idh", "codel"):
        X = X[~((X[f"{g}_a"] != "") & (X[f"{g}_b"] != "") & (X[f"{g}_a"] != X[f"{g}_b"]))]
    X = X.copy()
    X["linked"] = [sheet_uf.find(a) == sheet_uf.find(b) for a, b in zip(X.key_a, X.key_b)]
    X["mgmt_equal"] = X.mgmt_index_a.notna() & X.mgmt_index_b.notna() & ((X.mgmt_index_a - X.mgmt_index_b).abs() < .5)
    X["eor_equal"] = (X.eor_a != "") & (X.eor_a == X.eor_b)
    X["surv_diff_days"] = (X.surv_a - X.surv_b).abs()
    return X


def _location(args):
    key, t2f, seg = args
    try:
        a = np.asanyarray(nib.as_closest_canonical(nib.load(data_file(t2f))).dataobj)
        s = np.asanyarray(nib.as_closest_canonical(nib.load(data_file(seg))).dataobj) > 0
    except Exception:
        return key, None
    brain = a != 0
    if not s.any() or not brain.any() or s.shape != brain.shape:
        return key, None
    idx = np.where(brain)
    lo = np.array([i.min() for i in idx], float)
    hi = np.array([i.max() for i in idx], float)
    c = np.array([i.mean() for i in np.where(s)])
    return key, ((c - lo) / np.maximum(hi - lo, 1)).tolist()


def run_dups(a, P):
    D = load_yaml("phase1.yaml")["duplicates"]
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    links = pd.read_csv(P["work"]["links"], dtype=str) if Path(P["work"]["links"]).exists() else \
        pd.DataFrame(columns=["pdgm_key", "alptdg_key"])
    uf = UnionFind()
    for _, r in links.iterrows():
        uf.union(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}")
    pt = patient_table(man)
    have = {c: int(pt[pt.cohort == c].surv.notna().sum()) for c in sorted(set(pt.cohort))}
    print("patients with sex, age and survival (deceased) per cohort:", have)
    X = candidates(pt, uf, D["survival_tolerance_days"], D["age_tolerance_years"])
    pairs_linked = [(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}") for _, r in links.iterrows()]
    lk = [(x, y) for x, y in pairs_linked if x in pt.index and y in pt.index]
    lk_surv = [(x, y) for x, y in lk if pt.surv.notna()[x] and pt.surv.notna()[y]]
    direct = {frozenset(x) for x in lk_surv}            # pairs of the mapping sheet (not pairs inside a chain)
    passed = X[[frozenset((a_, b_)) in direct for a_, b_ in zip(X.key_a, X.key_b)]]
    print(f"rule check on the mapping sheet: {len(passed)} of {len(lk_surv)} linked pairs with survival data pass "
          f"the clinical rule ({len(lk)} linked pairs in the data)")
    C = X[~X.linked].copy()
    print(f"clinical candidates (not linked): {len(C)}")

    C["location_dist"], C["verdict"] = np.nan, "clinical only (no image check)"
    thr = None
    if not a.no_images and len(C):
        keys = sorted(set(C.key_a) | set(C.key_b) | {k for p in lk for k in p})
        todo = [(k, pt.t2f[k], pt.expert_mask[k]) for k in keys
                if isinstance(pt.expert_mask[k], str) and pt.expert_mask[k] and isinstance(pt.t2f[k], str)]
        with ProcessPoolExecutor(a.jobs) as ex:
            loc = {k: v for k, v in ex.map(_location, todo) if v is not None}
        dist = lambda x, y: float(np.linalg.norm(np.subtract(loc[x], loc[y]))) if x in loc and y in loc else np.nan  # noqa
        d_link = np.array([dist(x, y) for x, y in lk])
        d_link = d_link[np.isfinite(d_link)]
        d_rand = np.array([dist(lk[i][0], lk[j][1]) for i in range(len(lk)) for j in range(len(lk)) if i != j])
        d_rand = d_rand[np.isfinite(d_rand)]
        if len(d_link) >= 5:
            thr = float(np.quantile(d_link, 0.9))
            print(f"lesion-position distance: linked pairs median {np.median(d_link):.3f} (90th pct {thr:.3f}), "
                  f"unrelated pairs median {np.median(d_rand):.3f}; "
                  f"{(d_rand <= thr).mean():.0%} of unrelated pairs fall under the threshold")
        else:
            thr = float(D["location_threshold_fallback"])
            print(f"fewer than 5 linked pairs with images: fixed lesion-position threshold {thr}")
        C["location_dist"] = [dist(x, y) for x, y in zip(C.key_a, C.key_b)]
        C["verdict"] = np.where(C.location_dist.isna(), "no image check possible (kept)",
                                np.where(C.location_dist <= thr, "likely same patient", "different lesion position"))
    keep = C[C.verdict != "different lesion position"]
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    cols = ["key_a", "key_b", "sex", "age_a", "age_b", "yrs_a", "yrs_b", "surv_a", "surv_b", "surv_diff_days",
            "idh_a", "idh_b", "codel_a", "codel_b", "mgmt_equal", "eor_equal", "location_dist", "verdict"]
    C[cols].sort_values(["verdict", "surv_diff_days"]).to_csv(out / "duplicate_candidates.csv", index=False)
    print(C[cols].to_string(index=False) if len(C) else "no candidate pairs")
    sus_file = Path(P["work"]["links"]).with_name("suspected_links.csv")
    old = pd.read_csv(sus_file, dtype=str) if sus_file.exists() else pd.DataFrame(columns=["key_a", "key_b", "reason"])
    old = old[~old.reason.astype(str).str.startswith("clinical")]       # this check's rows are rewritten each time
    new = pd.DataFrame(dict(key_a=keep.key_a, key_b=keep.key_b,
                            reason=["clinical match; " + v for v in keep.verdict]))
    allp = pd.concat([old, new]).drop_duplicates(["key_a", "key_b"])
    allp.to_csv(sus_file, index=False)
    print(f"suspected duplicate pairs written to {sus_file}: {len(allp)} (this check: {len(new)}); step 3 keeps each "
          "pair in one fold. Review work/audit/duplicate_candidates.csv; delete a row of suspected_links.csv only if "
          "the images show two different patients.")
    return 0


def run_splits(a, P):
    cfg = load_yaml("phase1.yaml")["split_checks"]
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    pat = pd.read_csv(P["work"]["patients"])
    sp = read_json(P["work"]["splits"])
    links = pd.read_csv(P["work"]["links"], dtype=str) if Path(P["work"]["links"]).exists() else \
        pd.DataFrame(columns=["pdgm_key", "alptdg_key"])
    sus_file = Path(P["work"]["links"]).with_name("suspected_links.csv")
    sus = pd.read_csv(sus_file, dtype=str) if sus_file.exists() else pd.DataFrame(columns=["key_a", "key_b"])
    fail = []
    groups = {f"fold{k}": set(f) for k, f in enumerate(sp["folds"])}
    groups["heldout"] = set(sp["heldout"])
    names = list(groups)
    shared = {(x, y): len(groups[x] & groups[y]) for i, x in enumerate(names) for y in names[i + 1:]}
    n_shared = sum(shared.values())
    print(f"patients (unified IDs) shared between two of {names}: {n_shared}")
    if n_shared:
        fail.append(f"shared patients {[(k, v) for k, v in shared.items() if v]}")
    split_of = pat.set_index("patient_id").split
    m = man[man.patient_id.isin(split_of.index)].copy()
    m["split"] = m.patient_id.map(split_of)
    m["key"] = m.cohort + ":" + m.patient_key.astype(str)
    k_split = m[m.split.isin(names)].groupby("key").split.nunique()
    print(f"raw cohort keys whose scans fall in two splits: {(k_split > 1).sum()}")
    if (k_split > 1).any():
        fail.append(f"keys in two splits: {k_split[k_split > 1].index.tolist()[:10]}")
    key_split = m.drop_duplicates("key").set_index("key").split
    pairs = [(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}", "mapping sheet") for _, r in links.iterrows()]
    pairs += [(r.key_a, r.key_b, "suspected") for _, r in sus.iterrows()]
    bad = [(x, y, why, key_split.get(x), key_split.get(y)) for x, y, why in pairs
           if x in key_split.index and y in key_split.index and key_split[x] != key_split[y]]
    print(f"linked or suspected pairs split across two groups: {len(bad)} (of {len(pairs)} pairs)")
    if bad:
        fail.append(f"pairs split: {bad[:10]}")
    held_in_folds = groups["heldout"] & set().union(*[groups[f] for f in FOLDS])
    ext = set(sp.get("external", [])) & set().union(*groups.values())
    print(f"held-out patients also in a fold: {len(held_in_folds)}; external patients in a fold/held-out: {len(ext)}")
    if held_in_folds or ext:
        fail.append("held-out / external overlap")

    u = pat[pat.split.isin(names)]
    cnt = pd.crosstab([u.split], [u.cohorts, u.subtype])
    sc = m[m.split.isin(names)].merge(pat[["patient_id", "subtype"]], on="patient_id")
    scnt = pd.crosstab([sc.split], [sc.cohort, sc.subtype])
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    cnt.to_csv(out / "class_counts_patients.csv")
    scnt.to_csv(out / "class_counts_scans.csv")
    print("patients per split x cohorts x subtype (0 wildtype, 1 IDH-mut intact, 2 IDH-mut codeleted, -1 partial):")
    print(cnt.to_string())
    print("scans per split x cohort x subtype:")
    print(scnt.to_string())
    # per cohort: patients of each class with at least one scan of that cohort, in every validation fold
    mins = cfg["min_patients_per_class_per_fold"]
    pc = m[m.split.isin(FOLDS)].drop_duplicates(["patient_id", "cohort"]).merge(pat[["patient_id", "subtype"]],
                                                                               on="patient_id")
    for coh, mn in mins.items():
        t = pd.crosstab(pc[pc.cohort == coh].split, pc[pc.cohort == coh].subtype).reindex(index=FOLDS, fill_value=0)
        for c in (0, 1, 2):
            col = t[c] if c in t else pd.Series(0, index=FOLDS)
            if (col == 0).any():
                fail.append(f"{coh}: class {c} absent from {col[col == 0].index.tolist()}")
            elif (col < mn).any():
                print(f"WARNING {coh}: class {c} has fewer than {mn} patients in {col[col < mn].to_dict()} "
                      "(per-fold AUCs unstable: report pooled out-of-fold AUCs)")
    h = sha256(P["work"]["splits"])
    pre = prereg_path().read_text() if prereg_path().exists() else ""
    reg = re.search(r"SHA-256 of splits.json:\s*([0-9a-f]{64})", pre)
    print(f"splits.json SHA-256 {h}; PREREGISTRATION.md: "
          + ("not filled in yet (fill it in now)" if not reg else ("MATCHES" if reg.group(1) == h else "DIFFERS")))
    if reg and reg.group(1) != h:
        fail.append("splits.json differs from the SHA-256 in PREREGISTRATION.md")
    print(f"suspected duplicates merged by the split: {len(sp.get('suspected_duplicates_merged', []))}")
    return _verdict(fail)


def run_provenance(a, P):
    ov = Path(P["work"]["manifest"]).with_name("brats_overlap.csv")
    if not ov.exists():
        print(f"{ov} not found: run brats_overlap after step 3")
        return 1
    df = pd.read_csv(ov)
    if "clean" not in df.columns:
        print(f"{ov} has no patient-level provenance (old format): run brats_overlap again after step 3")
        return 1
    pat = pd.read_csv(P["work"]["patients"])
    d = df.drop_duplicates("patient_id").merge(pat[["patient_id", "split", "cohorts"]], on="patient_id")
    d["set"] = np.where(d.split == "heldout", "heldout", np.where(d.split.str.startswith("fold"), "cv", d.split))
    t = pd.crosstab([d.set, d.cohorts], d.status, margins=True)
    print("patients by nnU-Net provenance status:")
    print(t.to_string())
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    t.to_csv(out / "provenance_summary.csv")
    alp = d[d.cohorts.str.contains("ALPTDG")]
    for s in ("cv", "heldout"):
        x = alp[alp.set == s]
        print(f"{s}: UCSF-ALPTDG patients clean {int((x.clean == 'yes').sum())}, no clean fold "
              f"{int((x.clean == 'no').sum())}, unverified {int((x.clean == 'unverified').sum())} of {len(x)}")
    sc = df.merge(pat[["patient_id", "split"]], on="patient_id")
    alp_scans = sc[sc.cohort == "UCSF-ALPTDG"]
    print(f"UCSF-ALPTDG scans matched to a BraTS case: {(alp_scans.brats_id.fillna('') != '').sum()} of "
          f"{len(alp_scans)} (unmatched scans are 'unverified', not assumed clean)")
    return 0


def _fingerprint(args):
    sid, f = args
    import hashlib
    with np.load(f) as z:
        img = z["image"]
        c = tuple(int((z["mask_expert"] == v).sum()) for v in (1, 2, 3, 4)) if "mask_expert" in z.files else None
        return sid, hashlib.sha1(img.tobytes()).hexdigest(), c


def run_images(a, P):
    man = pd.read_csv(P["work"]["manifest"])
    cache = Path(P["work"]["cache"])
    todo = [(s, cache / f"{s}.npz") for s in man.scan_id if (cache / f"{s}.npz").exists()]
    with ProcessPoolExecutor(a.jobs) as ex:
        fp = pd.DataFrame(list(ex.map(_fingerprint, todo, chunksize=8)), columns=["scan_id", "image_sha1", "counts"])
    fp = fp.merge(man[["scan_id", "patient_id"]], on="scan_id")
    rows = []
    for col in ("image_sha1", "counts"):
        f = fp[fp[col].notna()]
        if col == "counts":
            f = f[f.counts.map(lambda c: sum(c) > 0)]
        for v, g in f.groupby(col):
            if g.patient_id.nunique() > 1:
                rows.append(dict(by=col, value=str(v), scans=";".join(g.scan_id), patients=";".join(g.patient_id)))
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["by", "value", "scans", "patients"]).to_csv(out / "image_duplicates.csv", index=False)
    print(f"{len(fp)} cached scans; groups of different patients with identical images: "
          f"{sum(r['by'] == 'image_sha1' for r in rows)}, with identical expert-mask label counts: "
          f"{sum(r['by'] == 'counts' for r in rows)}")
    for r in rows[:20]:
        print("  ", r)
    if rows:
        print("CHECK these scans: a duplicate across patients means a duplicate patient (merge before training) or a "
              "copy error")
    return 1 if any(r["by"] == "image_sha1" for r in rows) else 0


def _verdict(fail):
    if fail:
        print("FAILED:")
        for f in fail:
            print("  -", f)
        return 1
    print("ALL CHECKS PASSED")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["dups", "splits", "provenance", "images"])
    ap.add_argument("--no-images", action="store_true", help="dups: clinical rule only")
    ap.add_argument("--jobs", type=int, default=16)
    a = ap.parse_args()
    P = paths()
    buf = io.StringIO()

    class Tee(io.TextIOBase):
        def write(self, s):
            sys.__stdout__.write(s)
            buf.write(s)
            return len(s)
    with redirect_stdout(Tee()):
        code = {"dups": run_dups, "splits": run_splits, "provenance": run_provenance, "images": run_images}[a.what](a, P)
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.what}.txt").write_text(buf.getvalue())
    sys.exit(code)


if __name__ == "__main__":
    main()
