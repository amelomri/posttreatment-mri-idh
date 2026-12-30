"""Pre-launch audit of the final evaluation, IDs ONLY (Mac; 10 December 2026).
Reads identifier and exposure columns only. Never reads an IDH / 1p19q / subtype column, never opens a LOCKED_* table,
never opens an image or mask of a held-out or external patient. Writes:
  exposure_heldout_external.csv   exposure class of every held-out / external patient for each mask source
  audit_separation.json           every check with PASS / FAIL and counts
Run: ~/venvs/gate0/bin/python -I audit_separation_ids_only.py"""
import csv
import glob
import json
import re
from pathlib import Path

import openpyxl
import pandas as pd

H = Path.home()
OUT = H / "paper2_final_prelaunch"
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
AB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213"
SPLIT = json.load(open(H / "paper2_amend_bundle/inputs/splits_v2.json"))
R = {}


def check(name, ok, **info):
    R[name] = dict(result="PASS" if ok else "FAIL", **info)


S = pd.read_parquet(G0 / "tables/scans.parquet")                       # IDs only: no label column in this table
HO = set(SPLIT["heldout"])
DEV = set().union(*map(set, SPLIT["folds"]))
HS = S[S.patient_id.isin(HO)]
ho_alptdg_scans = set(HS[HS.cohort == "UCSF-ALPTDG"].scan_id)
ho_pdgm_scans = set(HS[HS.cohort == "UCSF-PDGM"].scan_id)

# ---- 1. split integrity
check("split: held-out and development patient sets disjoint", not (HO & DEV), heldout=len(HO), development=len(DEV))
check("split: scans.parquet held-out patients == splits_v2 held-out", set(S[S.split == "heldout"].patient_id) == HO)

# ---- 2. classification fold models: train / inner-validation / outer lists contain no held-out patient
aud = {}
for f in glob.glob(str(H / "paper2_gate12_results/**/jobs/train__*__true__f*_s*/audit.json"), recursive=True) + \
        glob.glob(str(H / "paper2_stage6_results/**/jobs/train__*__true__f*_s*/audit.json"), recursive=True):
    a = json.load(open(f))
    key = (a["variant"], a["fold"], a["seed"])
    ids = set(a["train_patients"]) | set(a["inner_val_patients"]) | set(a["outer_patients"])
    aud.setdefault(key, []).append(dict(ids=ids, violation=a["violation"], file=f))
for v in ["armA", "armC", "robust", "imaging_only", "resnet18", "multitask"]:
    keys = [k for k in aud if k[0] == v]
    bad = sorted({p for k in keys for r in aud[k] for p in r["ids"] & HO})
    viol = [r["file"] for k in keys for r in aud[k] if r["violation"]]
    outside_dev = sorted({p for k in keys for r in aud[k] for p in r["ids"] - DEV})
    check(f"fold models {v}: no held-out patient in train / inner-validation / outer lists",
          len(keys) == 15 and not bad and not viol and not outside_dev,
          models_with_audit=len(keys), heldout_found=bad, violations=viol, ids_outside_development=outside_dev[:10])

# ---- 3. threshold data: deterministic out-of-fold predictions (deep) and Gate 0 out-of-fold predictions (radiomics)
P = pd.read_csv(H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv",
                usecols=["patient_id"])
O = pd.read_parquet(G0 / "gate0_TRUE/oof_UCSF-ALPTDG.parquet", columns=["patient_id"])
check("thresholds (deep): deterministic predictions contain development patients only",
      set(P.patient_id) <= DEV and not set(P.patient_id) & HO, patients=P.patient_id.nunique())
check("thresholds (radiomics, volumes, age): Gate 0 out-of-fold predictions contain development patients only",
      set(O.patient_id) <= DEV and not set(O.patient_id) & HO, patients=O.patient_id.nunique())

# ---- 4. second-stage inputs (E / K-c): development tables only
for t in ["age_dev", "strata_dev"]:
    T = pd.read_parquet(G0 / f"tables/{t}.parquet", columns=["patient_id", "split"])
    check(f"second stage input {t}: development patients only", set(T.patient_id) <= DEV and not set(T.patient_id) & HO,
          patients=T.patient_id.nunique(), splits=sorted(T.split.unique()))
L = pd.read_csv(H / "paper2_amend_bundle/inputs/labels_dev.csv", usecols=["patient_id"])
check("second stage input labels_dev.csv: development patients only (patient_id column only read)",
      set(L.patient_id) <= DEV and not set(L.patient_id) & HO, patients=L.patient_id.nunique())

# ---- 5. independent nnU-Net (825 cases): no UCSF-ALPTDG or UCSD-PTGBM BraTS patient, no UCSF / UCSD site
C = pd.read_csv(H / "paper2_radiogenomics/lambda_amend/nnunet/lists/cases_825.csv")
train_bp = set(C.brats_patient)
D = pd.read_csv(AB / "alptdg_brats_dice.csv", usecols=["scan", "patient", "best"])
alptdg_bp = {re.match(r"(BraTS-GLI-\d{5})", b).group(1) for b in D.best.dropna()}
wb = openpyxl.load_workbook(H / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx",
                            read_only=True)
ws = wb["Cinical info"]
rows = ws.iter_rows(min_row=1, max_col=2, values_only=True)              # columns A-B only: 'ID', 'BraTS ID'
hdr = next(rows)
assert list(hdr) == ["ID", "BraTS ID"], hdr
U = pd.DataFrame([r for r in rows if r[0]], columns=["ID", "BraTS ID"])
ucsd_bp = {re.match(r"(BraTS-GLI-\d{5})", str(b)).group(1) for b in U["BraTS ID"].dropna() if re.match(r"BraTS-GLI-\d{5}", str(b))}
check("independent nnU-Net: 825 cases / 275 BraTS patients", len(C) == 825 and len(train_bp) == 275,
      cases=len(C), brats_patients=len(train_bp), sites=C.Site.value_counts().to_dict())
check("independent nnU-Net: no UCSF / UCSD site case", not set(C.Site) & {"UCSF", "UCSD"}, sites=sorted(set(C.Site)))
check("independent nnU-Net: no UCSF-ALPTDG BraTS patient in training", not (train_bp & alptdg_bp),
      alptdg_brats_patients=len(alptdg_bp), overlap=sorted(train_bp & alptdg_bp))
check("independent nnU-Net: no UCSD-PTGBM BraTS patient in training", not (train_bp & ucsd_bp),
      ucsd_rows=len(U), ucsd_brats_patients=len(ucsd_bp), overlap=sorted(train_bp & ucsd_bp))

# ---- 6. PDGM - ALPTDG links: every linked or merged patient carries one unified ID in one partition
part = S.groupby("patient_id").split.nunique()
check("links: every unified patient in exactly one partition", (part == 1).all(), multi=part[part > 1].index.tolist())
kmap = {f"{c}:{k}": p for c, k, p in zip(S.cohort, S.patient_key, S.patient_id)}
merged = [[kmap.get(k) for k in grp] for grp in SPLIT["suspected_duplicates_merged"]]
check("links: suspected duplicates merged into one unified patient", all(len(set(m) - {None}) <= 1 for m in merged),
      groups=len(merged))
both = HS.groupby("patient_id").cohort.nunique()
both = set(both[both > 1].index)
merged_ids = {p for m in merged for p in m if p}
verified = sorted(both - merged_ids)
check("links: held-out patients in both ALPTDG and PDGM = 12 verified pairs + merged suspected duplicates, "
      "one unified ID each, all in the held-out partition", len(verified) == 12,
      in_both_cohorts=len(both), verified_pairs=len(verified), merged_suspected_duplicates=sorted(both & merged_ids))

# ---- 7. masks of held-out patients on the Mac: none
mdirs = [Path(p).name for p in glob.glob(str(H / "paper2_amend_results/**/masks*/*"), recursive=True)] + \
        [Path(p).name for p in glob.glob(str(H / "paper2_amend_results/FINAL/rq3_masks_indep/*"))]
check("Mac: no automatic-mask folder of a held-out examination", not (set(mdirs) & (ho_alptdg_scans | ho_pdgm_scans)),
      mask_folders=len(mdirs))

# ---- 8. exposure class of every held-out / external patient for each mask source
E = pd.read_csv(AB / "patients_appendix_b.csv",
                usecols=["patient_id", "cohorts", "split", "folds_seen", "seg_eligible", "strict_clean"])
E = E[E.patient_id.isin(HO)]
UE = pd.read_csv(AB / "ucsd_patients_appendix_b.csv",
                 usecols=["patient_id", "split", "n_brats_cases", "folds_seen", "seg_eligible", "strict_clean"])


def cls(r):
    if r.strict_clean:
        return "strict clean (no fold model saw the patient)"
    if r.seg_eligible:
        return "segmentation-eligible (at least one fold model never saw the patient)"
    return "not eligible (every fold model saw the patient): no eligible-fold mask"


rows = []
for r in E.itertuples():
    rows.append(dict(patient_id=r.patient_id, cohort=r.cohorts, split="heldout",
                     classification_models="unseen (development folds only; audits above)",
                     expert_mask="expert (no model exposure)",
                     eligible_fold_stage4=cls(r) + (" [pre-operative PDGM only: not segmented]"
                                                    if "ALPTDG" not in str(r.cohorts) else ""),
                     folds_seen=r.folds_seen,
                     independent_nnunet="independent (not in the 825-case training set; checked)"))
for r in UE.itertuples():
    rows.append(dict(patient_id=r.patient_id, cohort="UCSD-PTGBM", split="external",
                     classification_models="unseen (never used)", expert_mask="expert (no model exposure)",
                     eligible_fold_stage4=cls(r), folds_seen=r.folds_seen,
                     independent_nnunet="independent (not in the 825-case training set; checked)"))
X = pd.DataFrame(rows)
X.to_csv(OUT / "exposure_heldout_external.csv", index=False)
summ = X.groupby(["cohort", "eligible_fold_stage4"]).size().reset_index(name="patients")
R["exposure summary (eligible-fold Stage 4 masks)"] = summ.to_dict("records")
R["held-out counts (IDs only)"] = HS.groupby("cohort").agg(patients=("patient_id", "nunique"),
                                                           examinations=("scan_id", "size"),
                                                           first_exams=("first_exam", "sum")).reset_index().to_dict("records")
json.dump(R, open(OUT / "audit_separation.json", "w"), indent=1, default=str)
for k, v in R.items():
    print(v.get("result", "") if isinstance(v, dict) else "", "|", k, "|",
          {kk: vv for kk, vv in v.items() if kk != "result"} if isinstance(v, dict) else v)
