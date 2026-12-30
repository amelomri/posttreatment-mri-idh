"""REHEARSAL, part 2b (Mac, development data only): a Phase A output folder in the exact Phase A format, filled with
DEVELOPMENT stand-ins, so that the final phase_b.py runs end to end before the code freeze. Nothing held-out or
external is read. Every number produced from it is meaningless (code test only), except the cross-checks below.

Stand-ins
  alptdg_heldout   development UCSF-ALPTDG patients of folds 0-3, both visits, every condition of the deterministic
                   pass c (expert, auto, restoreET, relabelET; indep, indep_restoreET, indep_relabelET)
  ucsd             development patients of fold 4, visit 1 only (patient labels re-tagged cohort UCSD-PTGBM, measured)
  pdgm_pair        12 development patients with UCSF-ALPTDG and UCSF-PDGM examinations (pre-operative = their first
                   PDGM examination); deep predictions random (seeded): pass c has no PDGM inference
  deep             pass c probabilities copied to the 5 fold slots (15 rows per model x condition, as Phase A)
  multi-task       stored Gates 1-2 out-of-fold multi-task probability (p1 + p2), expert condition, visit 1
  radiomics        every condition gets the development table features of its examination (expert features)
  mask QC          every automatic mask passes, except two planted failures (one per source)
  components       stage 6 / amendment component summaries (rq3_errors_mac*.csv)
  locked tables    the development tables (pyradiomics_dev, volumetric_dev, age_dev, strata_dev)
  ~/venvs/gate0/bin/python -I rehearsal_phaseb_inputs.py --out ~/paper2_final_rehearsal/part2b"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
DET = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv"
DETI = H / "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf/detinf_predictions.csv"
MT = H / "paper2_gate12_results/MERGED/jobs"
TAB = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
COMP = [(H / "paper2_stage6_results/FINAL/rq3_errors_mac.csv", "auto"),
        (H / "paper2_amend_results/FINAL/rq3_errors_mac_indep.csv", "indep")]
ELIG = H / "paper2_amend_bundle/inputs/eligibility_dev.csv"
SCAN_COLS = ["scan_id", "patient_id", "cohort", "set", "visit", "root", "t1n", "t1c", "t2w", "t2f", "expert_mask",
             "label_map", "eligible_source", "strict_clean"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    PA = out / "PHASE_A"
    PA.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2026)
    D = pd.read_csv(DET)
    DI = pd.read_csv(DETI)
    DI = DI[DI.condition.str.startswith("indep")]
    D = pd.concat([D, DI], ignore_index=True)
    D["scan_id"] = D.base_scan + "__" + D.condition
    fold_of = D.drop_duplicates("patient_id").set_index("patient_id").fold
    D["set"] = np.where(D.fold == 4, "ucsd", "alptdg_heldout")
    D = D[(D.set == "alptdg_heldout") | (D.visit == 1)]
    E = pd.read_csv(ELIG)
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    miss = E.folds_seen.map(lambda s: sorted({f"f{k}" for k in range(5)} - set(str(s).split(","))))
    src = dict(zip(E.patient_id, miss.map(lambda m: f"M2:{m[0][1:]}" if len(m) == 1 else "M1")))
    D["mask_source"] = np.where(D.condition == "expert", "expert",
                                np.where(D.condition.str.startswith("indep"), "indep",
                                         D.patient_id.map(src).fillna("M2:0")))
    keep = ["scan_id", "p_mut", "p0", "p1", "p2", "condition", "base_scan", "patient_id", "set", "visit", "mask_source",
            "variant", "seed"]
    D = D[keep]
    rows = [D.assign(fold=k) for k in range(5)]                 # 15 rows per model x condition, as Phase A
    # multi-task: alptdg_heldout expert visit 1, stored out-of-fold (p1 + p2), 15 slots
    X = D[(D.set == "alptdg_heldout") & (D.condition == "expert") & (D.visit == 1)].drop_duplicates("scan_id")
    for s in range(3):
        O = pd.concat([pd.read_csv(MT / f"train__multitask__true__f{k}_s{s}/oof_predictions.csv") for k in range(5)])
        O = O[O.visit == 1].assign(p_mut=lambda o: o.p1 + o.p2)[["scan_id", "p_mut", "p0", "p1", "p2"]]
        m = X.drop(columns=["p_mut", "p0", "p1", "p2", "variant", "seed"]).merge(
            O.rename(columns={"scan_id": "base_scan"}), on="base_scan")
        rows += [m.assign(variant="multitask", seed=s, fold=k) for k in range(5)]
    # PDGM pairs: 12 development patients of folds 0-3 with both cohorts; first PDGM examination
    sc = pd.read_parquet(TAB / "scans.parquet")
    pdgm = sc[(sc.cohort == "UCSF-PDGM") & sc.first_exam.astype(bool)].drop_duplicates("patient_id")
    alp = set(X.patient_id)
    pairs = pdgm[pdgm.patient_id.isin(alp)].sort_values("patient_id").head(12)
    if len(pairs) != 12:
        raise SystemExit(f"only {len(pairs)} development pairs")
    pp = []
    for r in pairs.itertuples():
        for v in ("armA", "armC", "robust", "imaging_only"):
            for s in range(3):
                p = rng.uniform(0.02, 0.98, 5)
                for k in range(5):
                    pp.append(dict(scan_id=f"{r.scan_id}__expert", p_mut=p[k], p0=1 - p[k], p1=p[k] / 2, p2=p[k] / 2,
                                   condition="expert", base_scan=r.scan_id, patient_id=r.patient_id, set="pdgm_pair",
                                   visit=0, mask_source="expert", variant=v, seed=s, fold=k))
    rows.append(pd.DataFrame(pp))
    DP = pd.concat(rows, ignore_index=True)
    DP["checkpoint_sha256"] = "rehearsal"
    DP.to_csv(PA / "deep_predictions.csv", index=False)
    # repeat floor stand-in (Phase A format): 12 conditions per fold model, difference 0
    fl = []
    for (v, k, s), g in DP.groupby(["variant", "fold", "seed"]):
        g = g.drop_duplicates("scan_id").head(12)
        fl.append(g.assign(p_mut_repeat=g.p_mut, abs_diff=0.0)[["scan_id", "p_mut_repeat", "p_mut", "variant", "fold",
                                                                 "seed", "abs_diff"]])
    pd.concat(fl, ignore_index=True).to_csv(PA / "deep_floor.csv", index=False)
    # conditions
    age = pd.read_parquet(TAB / "age_dev.parquet")[["scan_id", "age"]]
    C = DP.drop_duplicates("scan_id")[["scan_id", "condition", "mask_source", "base_scan", "patient_id", "set",
                                       "visit"]]
    C = C.merge(age.rename(columns={"scan_id": "base_scan"}), on="base_scan", how="left").sort_values("scan_id")
    C.to_csv(PA / "conditions.csv", index=False)
    # radiomics / volumes of the conditions Phase A extracts (not alptdg expert, not pdgm_pair)
    W = C[~((C.set == "alptdg_heldout") & (C.condition == "expert")) & (C.set != "pdgm_pair")]
    R = pd.read_parquet(TAB / "pyradiomics_dev.parquet")
    V = pd.read_parquet(TAB / "volumetric_dev.parquet")
    rc = [c for c in R.columns if "__" in c]
    meta = ["patient_id", "scan_id", "timepoint", "cohort", "split", "first_exam"]
    vc = [c for c in V.columns if c not in meta]
    Rf = W[["scan_id", "base_scan"]].merge(R[["scan_id"] + rc].rename(columns={"scan_id": "base_scan"}), on="base_scan")
    Vf = W[["scan_id", "base_scan"]].merge(V[["scan_id"] + vc].rename(columns={"scan_id": "base_scan"}), on="base_scan")
    Rf.drop(columns="base_scan").to_csv(PA / "radiomics_conditions.csv", index=False)
    Vf.drop(columns="base_scan").to_csv(PA / "volumetric_conditions.csv", index=False)
    pd.DataFrame(dict(scan_id=W.scan_id, notes="rehearsal stand-in", seconds=0.0)).to_csv(
        PA / "radiomics_notes.csv", index=False)
    # mask QC (two planted failures) and components
    ex = C[C.set != "pdgm_pair"].drop_duplicates("base_scan")
    has_auto = set(C[C.condition == "auto"].base_scan)
    q = []
    for r in ex.itertuples():
        for m in (["auto"] if r.base_scan in has_auto else []) + ["indep"]:
            q.append(dict(scan_id=r.base_scan, mask=m, labels="0,1,2,3,4", labels_ok=True, lesion_voxels=5000,
                          not_empty=True, qc_pass=True))
    Q = pd.DataFrame(q)
    a1 = Q[(Q["mask"] == "auto") & Q.scan_id.str.endswith("time1")].scan_id.iloc[3]
    i1 = Q[(Q["mask"] == "indep") & Q.scan_id.str.endswith("time1")].scan_id.iloc[7]
    for s, m in ((a1, "auto"), (i1, "indep")):
        Q.loc[(Q.scan_id == s) & (Q["mask"] == m), ["lesion_voxels", "not_empty", "qc_pass"]] = [40, False, False]
    Q.to_csv(PA / "mask_qc.csv", index=False)
    comp = []
    meta_ex = ex.set_index("base_scan")
    for f, kind in COMP:
        e = pd.read_csv(f)
        e = e[e.scan_id.isin(meta_ex.index)]
        e = e.assign(patient_id=e.scan_id.map(meta_ex.patient_id), set=e.scan_id.map(meta_ex.set),
                     visit=e.scan_id.map(meta_ex.visit), mask=kind,
                     source=("indep" if kind == "indep" else e.scan_id.map(meta_ex.patient_id).map(src).fillna("M2:0")))
        comp.append(e)
    pd.concat(comp, ignore_index=True).to_csv(PA / "mask_components.csv", index=False)
    sums = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(PA.glob("*"))
                   if f.is_file() and f.name != "SHA256SUMS")
    (PA / "SHA256SUMS").write_text(sums)
    # labels (development), the fold-4 stand-in patients re-tagged as UCSD-PTGBM
    L = pd.read_parquet(TAB / "labels_dev.parquet")
    uc = set(D[D.set == "ucsd"].patient_id)
    L.loc[L.patient_id.isin(uc), ["cohorts", "cohort_group", "idh_provenance"]] = ["UCSD-PTGBM", "UCSD", "measured"]
    L.to_csv(out / "labels_rehearsal.csv", index=False)
    # final_scans stand-in (strict clean flags only are read by Phase B)
    S = C.drop_duplicates("base_scan")[["base_scan", "patient_id", "set", "visit"]].rename(columns={"base_scan": "scan_id"})
    S["cohort"] = np.where(S.set == "pdgm_pair", "UCSF-PDGM", np.where(S.set == "ucsd", "UCSD-PTGBM", "UCSF-ALPTDG"))
    for c in ("root", "t1n", "t1c", "t2w", "t2f", "expert_mask", "label_map", "eligible_source"):
        S[c] = ""
    alp_p = sorted(S[S.set == "alptdg_heldout"].patient_id.unique())[:4]
    uc_p = sorted(uc)[:12]
    S["strict_clean"] = S.patient_id.isin(alp_p + uc_p) & (S.set != "pdgm_pair")
    (out / "inputs").mkdir(exist_ok=True)
    S[SCAN_COLS].to_csv(out / "inputs/final_scans.csv", index=False)
    I = dict(phase_a=str(PA), labels_csv=str(out / "labels_rehearsal.csv"), final_scans=str(out / "inputs/final_scans.csv"),
             locked=dict(pyradiomics="pyradiomics_dev", volumetric="volumetric_dev", age="age_dev", strata="strata_dev"),
             planted_qc_failures=[[a1, "auto"], [i1, "indep"]], pairs=pairs.patient_id.tolist())
    (out / "rehearsal_inputs.json").write_text(json.dumps(I, indent=1))
    print(f"deep rows {len(DP)}; conditions {len(C)} {C.groupby('set').size().to_dict()}; radiomics rows {len(Rf)}; "
          f"QC rows {len(Q)} (planted failures {a1} auto, {i1} indep); pairs {len(pairs)}; ucsd stand-in patients "
          f"{len(uc)}; strict clean {len(alp_p)} + {len(uc_p)}")


if __name__ == "__main__":
    main()
