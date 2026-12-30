"""POST HOC descriptive table (review preparation, 28 Dec 2026): age and time since surgery by IDH status and cohort,
first post-treatment examination of the analysed patients (development 189, held-out 46, UCSD-PTGBM 122).
Saved files only; no model, no inference, no fitting, no test.

Age: the frozen input file of the paper's age figure (figures_20261221/fig_c_age_by_idh_values.csv; cohort, class and
age only, no identifier), written by make_figures.py from age_dev.parquet (development, first examination),
LOCKED_heldout_age.parquet (held-out) and the Phase A conditions.csv (UCSD-PTGBM).
Time since surgery (days):
  UCSF-ALPTDG: Gate 0 tables strata_dev.parquet / LOCKED_heldout_strata.parquet, column since_surgery_days (the
    column used for the frozen time-since-surgery strata and the second-stage models), first examination
    (development: pyradiomics_dev first_exam, as make_figures.py; held-out: the visit-1 examination of the final
    predictions).
  UCSD-PTGBM: minus "Days from Acquisition to Date of initial surgery, treatment or diagnosis" of the TCIA clinical
    file, the definition already in the project code (src/radiogenomics/data_checks.py line 195); first examination =
    the visit-1 examination of the final predictions. Not used in any frozen analysis.
Labels by column name only; nothing patient-level is written or printed.
Run: ~/venvs/gate0/bin/python -I -B b5_age_time_by_idh.py <out_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
FIGC = H / "paper2_final_results/figures_20261221/fig_c_age_by_idh_values.csv"
T = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
SPLIT = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split/v2/patients.csv"
LABDEV = H / "paper2_gate12_bundle/inputs/labels_dev.csv"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv"
XLSX = H / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
COH = {"Development (UCSF-ALPTDG)": "development", "Held-out UCSF-ALPTDG": "heldout",
       "External UCSD-PTGBM": "ucsd"}
UCSD_COL = "Days from Acquisition to Date of initial surgery, treatment or diagnosis"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stats(v, n_total):
    v = np.asarray([x for x in v if x is not None and np.isfinite(x)], float)
    out = dict(n=len(v), n_missing=n_total - len(v))
    if len(v):
        out.update(mean=v.mean(), sd=v.std(ddof=1) if len(v) > 1 else np.nan, median=np.median(v),
                   q1=np.quantile(v, 0.25), q3=np.quantile(v, 0.75), min=v.min(), max=v.max())
    return out


def main(out):
    out = Path(out)
    rows = []
    # ---- age (frozen figure input)
    A = pd.read_csv(FIGC)
    for c, g in A.groupby("cohort", sort=False):
        for cls, gg in g.groupby("idh_class"):
            rows.append(dict(variable="age_years", cohort=COH[c], idh=cls, **stats(gg.age_years, len(gg))))
    # ---- labels and visit-1 examinations
    Ld = pd.read_csv(LABDEV, usecols=["patient_id", "idh_binary"])
    yd = {p: int(v) for p, v in zip(Ld.patient_id, Ld.idh_binary) if v in (0, 1)}
    pat = pd.read_csv(SPLIT, usecols=["patient_id", "idh", "split"])
    yh = {p: int(i == "mutant") for p, i, s in zip(pat.patient_id, pat.idh, pat.split)
          if s == "heldout" and i in ("mutant", "wildtype")}
    import re
    excl = re.findall(r'U\.patient_id != "([^"]+)"', PHASEB.read_text())
    U = pd.read_csv(APPB, usecols=["patient_id", "idh", "idh_src"])
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    yu = {p: int(i == "mutant") for p, i in zip(U.patient_id, U.idh)}
    P = pd.read_csv(PRED, usecols=["model", "base_scan", "condition", "patient_id", "set", "visit"])
    V1 = P[(P.condition == "expert") & (P.visit == 1) & (P.model == "armA")].drop_duplicates("patient_id")
    exam = dict(zip(V1.patient_id, V1.base_scan))
    hel_set = set(V1[V1.set == "alptdg_heldout"].patient_id)                 # held-out UCSF-ALPTDG only (not PDGM)
    yh = {p: v for p, v in yh.items() if p in hel_set}
    FE = pd.read_parquet(T / "pyradiomics_dev.parquet", columns=["patient_id", "scan_id", "cohort", "first_exam"])
    FE = FE[(FE.cohort == "UCSF-ALPTDG") & FE.first_exam].set_index("patient_id").scan_id.to_dict()
    Sd = pd.read_parquet(T / "strata_dev.parquet", columns=["scan_id", "since_surgery_days"]).set_index("scan_id")
    Sh = pd.read_parquet(T / "LOCKED_heldout_strata.parquet", columns=["scan_id", "since_surgery_days"]).set_index("scan_id")
    X = pd.read_excel(XLSX, "Cinical info", usecols=lambda c: str(c).strip() in ("ID", UCSD_COL))
    X.columns = [str(c).strip() for c in X.columns]                           # as data_checks.py line 192
    X["v"] = -pd.to_numeric(X[UCSD_COL], errors="coerce")                     # data_checks.py line 195
    Xu = X.set_index("ID").v
    tss = {"development": (yd, {p: Sd.since_surgery_days.get(FE.get(p)) for p in yd}),
           "heldout": (yh, {p: Sh.since_surgery_days.get(exam.get(p)) for p in yh}),
           "ucsd": (yu, {p: Xu.get(exam.get(p)) for p in yu})}
    check = {}
    for c, (y, v) in tss.items():
        check[c] = dict(patients=len(y), mutant=sum(y.values()),
                        exam_found=sum(1 for p in y if (FE.get(p) if c == "development" else exam.get(p)) is not None))
        for cls, name in ((1, "IDH-mutant"), (0, "IDH-wildtype")):
            pid = [p for p in y if y[p] == cls]
            vals = [None if v[p] is None or pd.isna(v[p]) else float(v[p]) for p in pid]
            rows.append(dict(variable="time_since_surgery_days", cohort=c, idh=name, **stats(vals, len(pid))))
    # age counts must match the label counts of the analysed sets
    for c, (y, _) in tss.items():
        n_age = int(sum(r["n"] + r["n_missing"] for r in rows if r["variable"] == "age_years" and r["cohort"] == c))
        if n_age != len(y):
            sys.exit(f"{c}: {n_age} age values vs {len(y)} analysed patients")
    R = pd.DataFrame(rows)[["variable", "cohort", "idh", "n", "n_missing", "mean", "sd", "median", "q1", "q3",
                            "min", "max"]]
    R.to_csv(out / "age_time_by_idh.csv", index=False, float_format="%.2f")
    src = {str(f): sha(f) for f in (FIGC, T / "strata_dev.parquet", T / "LOCKED_heldout_strata.parquet",
                                     T / "pyradiomics_dev.parquet", SPLIT, LABDEV, APPB, XLSX, PRED, PHASEB)}
    (out / "b5_sources.json").write_text(json.dumps(dict(sources=src, checks=check), indent=1))
    print(json.dumps(check))
    print(R.round(1).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
