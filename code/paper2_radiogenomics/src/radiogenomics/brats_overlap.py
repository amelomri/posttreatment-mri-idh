"""Which patients the segmentation models saw in training: patient-level provenance of the automatic masks (RQ3).

The segmentation models were trained with 5-fold cross-validation on 1080 BraTS 2024 post-treatment cases
(models/nnunet_v1/splits_final.json). That split is by CASE, not by patient: 278 of the 334 BraTS patients with
several cases have cases in different folds. BraTS 2024 includes the UCSF post-treatment cohort (and UCSD-PTGBM), so a
fold model may have been trained on a UCSF-ALPTDG scan or on ANOTHER scan of the same patient; its mask of that
patient would be unrealistically good.

1. Scan matching (run before step 3, cached in work/brats_matches.csv): each cohort scan's BraTS case, from the
   clinical table when it gives the BraTS ID (UCSD-PTGBM), else by the voxel counts of the four labels of the expert
   mask against the BraTS reference masks (exact, else within 0.5%; the relative distance is kept).
2. BraTS patients: BraTS-GLI-XXXXX-YYY = patient XXXXX, time point YYY. All BraTS cases of a matched patient belong
   to the project patient, also those not in the project's data. A BraTS patient matched by two different project
   patients is a duplicate patient under two IDs: written to work/suspected_links.csv (merged by step 3).
3. Provenance (after step 3, per unified patient_id, i.e. also the PDGM scan of a linked patient): fold k is CLEAN
   for the patient if none of the patient's BraTS cases is in fold k's training list. Status per patient:
     not_in_brats_cohort  only PDGM (pre-operative) scans: no fold model saw the patient -> OOF = M1, clean
     never_trained        matched, but no case in any training list (e.g. Paper 1's 270 test cases) -> M1, clean
     clean_fold           some folds clean -> OOF = M2:<first clean fold> (M1 if all five), clean
     no_clean_fold        every fold model trained on one of the patient's cases -> OOF = M2:<least exposed fold>,
                          NOT clean (excluded from the clean RQ3 analysis, counted in the report)
     unmatched            no BraTS match for any scan of a BraTS-cohort patient -> M1, clean = "unverified"
Output: work/brats_overlap.csv, one row per scan (scan_id, patient_id, brats_id, match, match_rel, val_fold,
patient_brats_cases, folds_trained, clean_folds, status, clean, oof_mask). preprocess.py stores oof_mask as mask
source "OOF"; phase1.py / evaluate.py report RQ3 on the clean patients.

Without the 1350 reference masks (laptop, Gate 0): --pool-volumes models/nnunet_v1/cv_pool_volumes.csv matches each
expert mask by its whole-tumour voxel count to the 1080 cases of the segmentation models' CV pool (exact and unique
only). A scan with no match is then "not in the CV pool": no fold model trained on it (status not_in_cv_pool, clean).
Checked on the real ALPTDG masks (2026-11-26): 468 of 596 scans match exactly one pool case, all 185 patients with
both scans matched map to one BraTS patient each, and the counts fit a random 80/20 by-case split of BraTS (both /
one / no scan in the pool: 185 / 98 / 15 patients, expected 191 / 95 / 12), i.e. the 128 others are most likely in
Paper 1's 270 held-out cases. Lambda re-matches with the reference masks (step 3 or 5 with --brats-labels: a cache made
with --pool-volumes is recomputed automatically).

Run:  python -m radiogenomics.brats_overlap --brats-labels <folder with BraTS-GLI-*.nii.gz reference masks>
      python -m radiogenomics.brats_overlap --pool-volumes models/nnunet_v1/cv_pool_volumes.csv
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd

from .io_utils import data_file, paths, read_json
from .preprocess import parse_label_map, remap


def counts(path, label_map=None):
    a = np.asanyarray(nib.load(data_file(path)).dataobj).astype(np.int16)
    if label_map:
        a = remap(a, label_map)
    return tuple(int((a == v).sum()) for v in (1, 2, 3, 4))


def _brats_counts(f):
    return f.name.replace(".nii.gz", ""), counts(f)


def _scan_volume(args):
    sid, path, lm = args
    return sid, sum(counts(path, parse_label_map(lm)))


def match_pool(man, pool_csv, cohorts, jobs):
    """scan_id, brats_id, match, match_rel against the CV pool volumes (exact, unique)"""
    pool = pd.read_csv(pool_csv, comment="#")
    by = pool.groupby("tumor_vol").case.apply(list).to_dict()
    m = man[man.cohort.isin(cohorts)]
    todo = [(r.scan_id, r.expert_mask, r.label_map) for _, r in m.iterrows()
            if isinstance(r.expert_mask, str) and r.expert_mask]
    with ProcessPoolExecutor(jobs) as ex:
        vol = dict(ex.map(_scan_volume, todo, chunksize=8))
    rows = []
    for _, r in m.iterrows():
        bid, how = "", "pool volume: not in the CV pool"
        if isinstance(r.get("brats_id"), str) and r.brats_id.strip():
            bid, how = r.brats_id.strip(), "clinical table"
        elif r.scan_id in vol and len(by.get(vol[r.scan_id], [])) == 1:
            bid, how = by[vol[r.scan_id]][0], "pool volume: exact"
        elif r.scan_id in vol and len(by.get(vol[r.scan_id], [])) > 1:
            how = "pool volume: ambiguous"
        rows.append(dict(scan_id=r.scan_id, cohort=r.cohort, patient_key=str(r.patient_key), brats_id=bid,
                         match=how, match_rel=0.0 if bid else np.nan))
    return pd.DataFrame(rows), pool.case.tolist()


def _scan_counts(args):
    sid, path, lm = args
    return sid, counts(path, parse_label_map(lm))


def brats_patient(case_id):
    """EXAM0002 -> PID0300"""
    return case_id.rsplit("-", 1)[0] if isinstance(case_id, str) and case_id.count("-") >= 3 else case_id


def match_scans(man, brats_labels, cohorts, jobs):
    """scan_id, brats_id, match, match_rel for the scans of the BraTS cohorts"""
    files = sorted(Path(brats_labels).glob("BraTS-GLI-*.nii.gz"))
    if not files:
        raise SystemExit(f"no BraTS-GLI-*.nii.gz reference masks in {brats_labels}")
    with ProcessPoolExecutor(jobs) as ex:
        ref = dict(ex.map(_brats_counts, files, chunksize=16))
    by_counts = {}
    for bid, c in ref.items():
        by_counts.setdefault(c, []).append(bid)
    keys, ids = np.array(list(ref.values()), float), list(ref.keys())
    m = man[man.cohort.isin(cohorts)]
    todo = [(r.scan_id, r.expert_mask, r.label_map) for _, r in m.iterrows()
            if isinstance(r.expert_mask, str) and r.expert_mask]
    with ProcessPoolExecutor(jobs) as ex:
        sc = dict(ex.map(_scan_counts, todo, chunksize=8))
    rows = []
    for _, r in m.iterrows():
        bid, how, rel = "", "none", np.nan
        if isinstance(r.get("brats_id"), str) and r.brats_id.strip():
            bid, how, rel = r.brats_id.strip(), "clinical table", 0.0
        elif r.scan_id in sc:
            c = sc[r.scan_id]
            d = np.abs(keys - np.array(c)).sum(1) / max(1, sum(c))
            j = int(np.argmin(d))
            rel = float(d[j])
            if c in by_counts and len(by_counts[c]) == 1:
                bid, how = by_counts[c][0], "exact voxel counts"
            elif rel < 0.005:
                bid, how = ids[j], f"voxel counts within {100 * rel:.2f}%"
        rows.append(dict(scan_id=r.scan_id, cohort=r.cohort, patient_key=str(r.patient_key), brats_id=bid,
                         match=how, match_rel=rel))
    return pd.DataFrame(rows), ids


def provenance(man, mt, split_sets, all_brats_ids, cohorts, pool_mode=False):
    by_patient = {}
    for b in set(all_brats_ids) | {c for s in split_sets for c in s}:
        by_patient.setdefault(brats_patient(b), set()).add(b)
    mt = mt.set_index("scan_id")
    rows = []
    for pid, g in man.groupby("patient_id"):
        in_brats_cohort = g.cohort.isin(cohorts).any()
        matched = {mt.loc[s, "brats_id"] for s in g.scan_id if s in mt.index and mt.loc[s, "brats_id"]}
        cases = set().union(*[by_patient.get(brats_patient(b), {b}) for b in matched]) if matched else set()
        trained = [k for k, s in enumerate(split_sets) if cases & s]
        clean_folds = [k for k in range(len(split_sets)) if k not in trained]
        if not in_brats_cohort:
            status, oof, clean = "not_in_brats_cohort", "M1", "yes"
        elif not matched and pool_mode and not any(
                str(mt.loc[s, "match"]).endswith("ambiguous") for s in g.scan_id if s in mt.index):
            status, oof, clean = "not_in_cv_pool", "M1", "yes"      # no scan in the 1080 training cases
        elif not matched:
            status, oof, clean = "unmatched", "M1", "unverified"
        elif not trained:
            status, oof, clean = "never_trained", "M1", "yes"
        elif clean_folds:
            status, oof, clean = "clean_fold", f"M2:{clean_folds[0]}", "yes"
        else:  # every fold saw the patient: the least exposed fold, flagged
            n = [len(cases & s) for s in split_sets]
            status, oof, clean = "no_clean_fold", f"M2:{int(np.argmin(n))}", "no"
        for _, r in g.iterrows():
            b = mt.loc[r.scan_id, "brats_id"] if r.scan_id in mt.index else ""
            m = mt.loc[r.scan_id] if r.scan_id in mt.index else None
            rows.append(dict(scan_id=r.scan_id, patient_id=pid, cohort=r.cohort, brats_id=b,
                             match=(m.match if m is not None else "cohort not in BraTS 2024 post-treatment"),
                             match_rel=(m.match_rel if m is not None else np.nan),
                             patient_brats_cases=";".join(sorted(cases)), folds_trained=";".join(map(str, trained)),
                             clean_folds=";".join(map(str, clean_folds)), status=status, clean=clean, oof_mask=oof))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--brats-labels", help="folder with the 1350 BraTS-GLI-*.nii.gz reference masks (Lambda)")
    g.add_argument("--pool-volumes", help="models/nnunet_v1/cv_pool_volumes.csv (laptop: no reference masks)")
    ap.add_argument("--splits", default=None, help="splits_final.json of the segmentation models "
                                                    "(default: models/nnunet_v1/splits_final.json)")
    ap.add_argument("--cohorts", nargs="*", default=["UCSF-ALPTDG", "UCSD-PTGBM"])
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--rematch", action="store_true", help="recompute work/brats_matches.csv")
    a = ap.parse_args()
    P = paths()
    sp = read_json(a.splits or Path(P["nnunet"]["model_folder"]) / "splits_final.json")
    split_sets = [set(f["train"]) for f in sp]
    val = {c: k for k, f in enumerate(sp) for c in f["val"]}
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    work = Path(P["work"]["manifest"]).parent
    mfile = work / "brats_matches.csv"
    pool_mode = bool(a.pool_volumes)
    cached = pd.read_csv(mfile, dtype={"patient_key": str}).fillna({"brats_id": ""}) if mfile.exists() else None
    if cached is not None and not pool_mode and cached.match.astype(str).str.startswith("pool volume").any():
        print(f"{mfile} was made with --pool-volumes: re-matching with the reference masks")
        cached = None
    if cached is not None and not a.rematch:
        mt = cached
        ids = (pd.read_csv(a.pool_volumes, comment="#").case.tolist() if pool_mode else
               sorted(f.name.replace(".nii.gz", "") for f in Path(a.brats_labels).glob("BraTS-GLI-*.nii.gz")))
        print(f"scan matches read from {mfile} (--rematch to recompute)")
    else:
        mt, ids = (match_pool(man, a.pool_volumes, a.cohorts, a.jobs) if pool_mode else
                   match_scans(man, a.brats_labels, a.cohorts, a.jobs))
        mt.to_csv(mfile, index=False)
        print(mt.groupby(["cohort", "match"]).size().to_string())
        print("wrote", mfile)

    # one BraTS patient matched by two project patients: the same person under two IDs
    m = mt[mt.brats_id != ""].assign(bp=lambda d: d.brats_id.map(brats_patient),
                                      key=lambda d: d.cohort + ":" + d.patient_key.astype(str))
    dup = [(bp, sorted(set(g.key))) for bp, g in m.groupby("bp") if g.key.nunique() > 1]
    sus_file = Path(P["work"]["links"]).with_name("suspected_links.csv")
    if dup:
        rows = [dict(key_a=k[0], key_b=x, reason=f"same BraTS patient {bp}") for bp, k in dup for x in k[1:]]
        old = pd.read_csv(sus_file) if sus_file.exists() else pd.DataFrame(columns=["key_a", "key_b", "reason"])
        new = pd.concat([old, pd.DataFrame(rows)]).drop_duplicates(["key_a", "key_b"])
        new.to_csv(sus_file, index=False)
        print(f"DUPLICATE PATIENTS: {len(dup)} BraTS patients matched by several project patients: {dup[:10]} "
              f"-> {sus_file} (step 3 keeps them in one fold)")
    else:
        print("no BraTS patient matched by two project patients (no duplicate under two IDs found this way)")

    if "patient_id" not in man.columns:
        print("manifest has no patient_id yet (step 3 not run): scan matching only; run again after step 3")
        return
    df = provenance(man, mt, split_sets, ids, a.cohorts, pool_mode)
    df["val_fold"] = [val.get(b, -1) if b else -1 for b in df.brats_id]
    out = work / "brats_overlap.csv"
    df.to_csv(out, index=False)
    grp = df.groupby("patient_id").cohort.agg(lambda c: "+".join(sorted(set(c))))
    pat = df.drop_duplicates("patient_id").assign(cohorts=lambda d: d.patient_id.map(grp))
    print("patients by provenance status (clean = the OOF mask's model never saw any scan of the patient):")
    print(pd.crosstab(pat.cohorts, pat.status).to_string())
    print(f"clean patients: {(pat.clean == 'yes').sum()}, not clean: {(pat.clean == 'no').sum()}, "
          f"unverified (no BraTS match): {(pat.clean == 'unverified').sum()} of {len(pat)}")
    print("wrote", out)


if __name__ == "__main__":
    main()
