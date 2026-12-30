"""Data checks requested before Gate 0 (supervisor's review, 2026-11-26). Run after step 3 (scripts/03_splits.sh
STAGE=split runs it); report: work/audit/data_checks.md (+ CSV tables in work/audit/).

  1. The 62 UCSF-PDGM <-> UCSF-ALPTDG overlaps, pair by pair. Method: the IDs come from the data providers' mapping
     sheet ("UCSF-PDGM Mapping"); each pair is checked independently on the clinical tables: sex, age at diagnosis
     (age at the scan minus the years since the first surgery; +-1.5 y), genotype (IDH, 1p/19q: no conflict),
     survival from the first surgery (+-7 days, both deceased), and as support MGMT index and extent of resection;
     with images (laptop / Lambda): lesion position (expert-mask centroid in the brain box, audit.py). Verdict:
     confirmed (sex, age and survival agree, no conflict) / consistent (sex and age agree, no conflict, survival not
     testable) / CONFLICT (any disagreement).
  2. BraTS 2024 at the patient level (brats_overlap.py, work/brats_overlap.csv): UCSF-ALPTDG and UCSD-PTGBM patients
     vs the 1080 cases of the segmentation models' cross-validation pool. Strict clean set = no case of the patient's
     BraTS patient in the pool (no fold model ever saw the patient); fold-clean = at least one fold model never saw
     the patient (enough for the out-of-fold mask). With IDH counts. UCSD-PTGBM from its clinical table (BraTS IDs).
  3. Clinical variables per cohort with % missing: age at scan, sex, time since surgery, radiotherapy and
     chemotherapy before the scan, treatment at the scan (clinical.py; treatment = descriptive only).
  4. IDH-mutant and 1p/19q-codeleted patients per cohort, in the held-out set and in each CV fold.

Run:  python -m radiogenomics.data_checks
"""
from pathlib import Path

import numpy as np
import pandas as pd

from .audit import _location, patient_table
from .brats_overlap import brats_patient
from .clinical import scan_clinical
from .io_utils import ROOT, data_file, load_yaml, paths, read_json

ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"
SUB = {0: "IDH-wildtype", 1: "IDH-mut intact", 2: "IDH-mut codeleted", -1: "IDH-mut 1p/19q unknown",
       -2: "no IDH (excluded)"}


def md_table(df):
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join("" if (isinstance(v, float) and np.isnan(v)) else
                                       (f"{v:.2f}" if isinstance(v, float) else str(v)) for v in r) + " |")
    return lines


# -------------------------------------------------------------------------------------------------------- 1 overlaps
def overlaps(P, out):
    D = load_yaml("phase1.yaml")["duplicates"]
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    links = pd.read_csv(P["work"]["links"], dtype=str)
    pt = patient_table(man)
    rows = []
    for _, r in links.iterrows():
        a, b = f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}"
        if a not in pt.index or b not in pt.index:
            rows.append(dict(pdgm=r.pdgm_key, alptdg=r.alptdg_key, verdict="NOT IN DATA",
                             note=f"missing: {[k for k in (a, b) if k not in pt.index]}"))
            continue
        x, y = pt.loc[a], pt.loc[b]
        sex_ok = (x.sex == y.sex) if x.sex and y.sex else None
        dx_a, dx_b = x.age - x.yrs, y.age - y.yrs
        age_d = abs(dx_a - dx_b) if np.isfinite(dx_a) and np.isfinite(dx_b) else np.nan
        age_ok = None if np.isnan(age_d) else age_d <= D["age_tolerance_years"]
        conf = [g for g in ("idh", "codel") if x[g] and y[g] and x[g] != y[g]]
        surv_d = abs(x.surv - y.surv) if np.isfinite(x.surv) and np.isfinite(y.surv) else np.nan
        surv_ok = None if np.isnan(surv_d) else surv_d <= D["survival_tolerance_days"]
        checks = [c for c in (sex_ok, age_ok, surv_ok) if c is not None]
        if conf or not all(checks):
            v = "CONFLICT"
        elif sex_ok and age_ok and surv_ok:
            v = "confirmed"
        elif sex_ok and age_ok:
            v = "consistent (survival not testable)"
        else:
            v = "not testable"
        rows.append(dict(pdgm=r.pdgm_key, alptdg=r.alptdg_key, sex=f"{x.sex}/{y.sex}",
                         age_dx=f"{dx_a:.1f}/{dx_b:.1f}", age_diff_y=age_d,
                         idh=f"{x.idh or '-'}/{y.idh or '-'}", codel=f"{x.codel or '-'}/{y.codel or '-'}",
                         surv_diff_d=surv_d,
                         mgmt_index=f"{x.mgmt_index:.0f}/{y.mgmt_index:.0f}" if np.isfinite(x.mgmt_index) and np.isfinite(y.mgmt_index) else "",
                         eor=f"{x.eor or '-'}/{y.eor or '-'}", genotype_conflict=",".join(conf), verdict=v,
                         _a=a, _b=b))
    T = pd.DataFrame(rows)
    # lesion position, when the images are there (FLAIR + expert mask readable)
    T["lesion_dist"] = np.nan
    have = [k for k in set(T.get("_a", pd.Series(dtype=str)).dropna()) | set(T.get("_b", pd.Series(dtype=str)).dropna())
            if isinstance(pt.t2f.get(k), str) and Path(data_file(pt.t2f[k])).exists()
            and Path(data_file(pt.t2f[k])).stat().st_size > 0]
    if have:
        loc = {k: v for k, v in map(_location, [(k, pt.t2f[k], pt.expert_mask[k]) for k in have]) if v is not None}
        T["lesion_dist"] = [float(np.linalg.norm(np.subtract(loc[a], loc[b]))) if a in loc and b in loc else np.nan
                            for a, b in zip(T._a, T._b)]
    T = T.drop(columns=[c for c in ("_a", "_b") if c in T])
    T.to_csv(out / "overlaps_62.csv", index=False)
    n = T.verdict.value_counts().to_dict()
    md = ["## 1. The 62 PDGM <-> ALPTDG overlaps, pair by pair", "",
          "Method: IDs from the data providers' mapping sheet (\"UCSF-PDGM Mapping\" in the ALPTDG workbook); each pair "
          "checked independently on the clinical tables: sex; age at diagnosis (age at the scan minus the years since "
          f"the first surgery, +-{D['age_tolerance_years']} y); IDH and 1p/19q (no conflict); survival from the first "
          f"surgery (+-{D['survival_tolerance_days']} days, both deceased); MGMT index and extent of resection as "
          "support; lesion position (expert-mask centroid in the brain box) when the images are available.", "",
          f"**Result: {len(T)} pairs: " + ", ".join(f"{k} {v}" for k, v in n.items()) + "**",
          f"(lesion position available for {int(T.lesion_dist.notna().sum())} pairs; median distance "
          f"{T.lesion_dist.median():.3f} in brain-box units)" if T.lesion_dist.notna().any() else
          "(lesion position: images not available on this machine)", "",
          "Columns: PDGM/ALPTDG values; age_dx = age at diagnosis; surv_diff_d = difference in days from first "
          "surgery to death.", ""]
    md += md_table(T)
    return md


# ---------------------------------------------------------------------------------------------- 2 BraTS / clean set
def clean_set(P, out):
    md = ["## 2. BraTS 2024 overlap at the patient level: clean set", ""]
    ov = Path(P["work"]["manifest"]).with_name("brats_overlap.csv")
    pat = pd.read_csv(P["work"]["patients"])
    sp = read_json(Path(P["nnunet"]["model_folder"]) / "splits_final.json")
    pool = {c for f in sp for c in f["val"]}
    pool_p = {brats_patient(c) for c in pool}
    rows = []
    if ov.exists():
        d = pd.read_csv(ov).fillna({"brats_id": "", "patient_brats_cases": ""})
        mt = Path(P["work"]["manifest"]).with_name("brats_matches.csv")
        how = pd.read_csv(mt).match.value_counts().to_dict() if mt.exists() else {}
        a = d[d.cohort == ALP]
        md += [f"Scan matching ({ALP}): " + ", ".join(f"{k}: {v}" for k, v in how.items()), ""]
        g = a.groupby("patient_id").agg(status=("status", "first"), clean=("clean", "first"),
                                        cases=("patient_brats_cases", "first"))
        g["in_pool"] = [len({c for c in s.split(";") if c} & pool) for s in g.cases]
        g = g.join(pat.set_index("patient_id")[["subtype", "split"]])
        g["set"] = np.where(g.split == "heldout", "held-out", np.where(g.split.str.startswith("fold"), "CV folds", g.split))
        g["group"] = np.where(g.in_pool == 0, "strict clean: no case in the 1080-case pool",
                              np.where(g.clean == "yes", "fold-clean: >= 1 fold model never saw the patient",
                                       np.where(g.clean == "no", "not clean: every fold model saw the patient",
                                                "unverified (no match)")))
        g["IDH"] = g.subtype.map(lambda s: "wildtype" if s == 0 else ("mutant" if s in (1, 2, -1) else "no IDH"))
        t = pd.crosstab([g.group], [g.IDH], margins=True, margins_name="total")
        t.to_csv(out / "clean_set_alptdg.csv")
        md += [f"**{ALP}** (unified patients; IDH from the patient label):", ""] + md_table(t.reset_index())
        t2 = pd.crosstab([g.set, g.group], [g.IDH])
        md += ["", "by split:", ""] + md_table(t2.reset_index())
        rows.append(g.assign(cohort=ALP))
    else:
        md.append(f"{ov} not found: run brats_overlap after step 3")
    # UCSD-PTGBM from its clinical table (BraTS ID per scan)
    C = load_yaml("cohorts.yaml").get("UCSD-PTGBM", {})
    f = ROOT / "data_metadata" / C.get("clinical", {}).get("file", "")
    if C and f.is_file():
        u = pd.read_excel(f, sheet_name=C["clinical"]["sheet"])
        u.columns = [str(c).strip() for c in u.columns]
        u["patient"] = u[C["clinical"]["key_col"]].astype(str).str.split("_").str[0]
        u["bp"] = u[C["clinical"]["brats_col"]].astype(str).map(brats_patient)
        u["case_in_pool"] = u[C["clinical"]["brats_col"]].isin(pool)
        u["bp_in_pool"] = u.bp.isin(pool_p)
        idh = u.groupby("patient")["IDH"].agg(lambda s: "mutant" if s.astype(str).str.contains("ut", case=False).any()
                                              else ("wildtype" if s.astype(str).str.contains("wild", case=False).any()
                                                    else "missing"))
        q = u.groupby("patient").agg(bp_in=("bp_in_pool", "any"), scans=("patient", "size")).join(idh)
        q["group"] = np.where(q.bp_in, "not strict clean: BraTS patient has a pool case", "strict clean")
        t = pd.crosstab(q.group, q.IDH, margins=True, margins_name="total")
        t.to_csv(out / "clean_set_ucsd.csv")
        md += ["", f"**UCSD-PTGBM** (clinical table, BraTS ID of every scan; {len(u)} scans, {len(q)} patients; "
               f"{int(u.case_in_pool.sum())} scans are pool cases): external test, binary IDH only", ""]
        md += md_table(t.reset_index())
    return md


# ------------------------------------------------------------------------------------------- 3 clinical variables
def clinical_vars(P, out):
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    c = scan_clinical(man)
    rows = []
    for coh, g in c.groupby("cohort"):
        pre = coh == PDGM
        for var, s in (("age at scan", g.age), ("sex", g.sex.replace("", np.nan)),
                       ("time since surgery (days)", g.since_surgery_days),
                       ("radiotherapy before scan", g.rt_before.replace("unknown", np.nan)),
                       ("chemotherapy before scan", g.chemo_before.replace("unknown", np.nan)),
                       ("on treatment at scan", g.on_treatment.replace("unknown", np.nan))):
            miss = float(s.isna().mean() * 100)
            if pd.api.types.is_numeric_dtype(s):
                summ = f"median {s.median():.0f} (IQR {s.quantile(.25):.0f}-{s.quantile(.75):.0f})" if s.notna().any() else ""
            else:
                summ = ", ".join(f"{k} {v}" for k, v in s.value_counts().items())
            if pre and var != "age at scan" and var != "sex":
                summ += " (pre-operative, treatment-naive by definition)"
            rows.append(dict(cohort=coh, variable=var, scans=len(s), missing_pct=round(miss, 1), summary=summ))
    # UCSD-PTGBM, from its table
    C = load_yaml("cohorts.yaml").get("UCSD-PTGBM", {})
    f = ROOT / "data_metadata" / C.get("clinical", {}).get("file", "")
    if C and f.is_file():
        u = pd.read_excel(f, sheet_name=C["clinical"]["sheet"])
        u.columns = [str(x).strip() for x in u.columns]
        num = lambda col: pd.to_numeric(u[col], errors="coerce") if col in u else pd.Series(np.nan, index=u.index)  # noqa
        cat = lambda col: u[col].replace({"Unknown": np.nan, "unknown": np.nan}) if col in u else pd.Series(np.nan, index=u.index)  # noqa
        surg = -num("Days from Acquisition to Date of initial surgery, treatment or diagnosis")
        rt = num("Days from Acquistion to Date of first radiation")
        ch = num("Days from Acquisition to Date of 1st chemo start")
        for var, s in (("age at scan", num("Patient's Age")), ("sex", cat("Sex at birth")),
                       ("time since surgery (days)", surg),
                       ("radiotherapy before scan", pd.Series(np.where(rt.isna(), np.nan, np.where(rt < 0, "yes", "no")))),
                       ("chemotherapy before scan", pd.Series(np.where(ch.isna(), np.nan, np.where(ch < 0, "yes", "no"))))):
            s = s.replace("nan", np.nan)
            summ = (f"median {s.median():.0f} (IQR {s.quantile(.25):.0f}-{s.quantile(.75):.0f})"
                    if pd.api.types.is_numeric_dtype(s) and s.notna().any() else
                    ", ".join(f"{k} {v}" for k, v in s.value_counts().items()))
            rows.append(dict(cohort="UCSD-PTGBM", variable=var, scans=len(s), missing_pct=round(float(s.isna().mean() * 100), 1),
                             summary=summ))
    T = pd.DataFrame(rows)
    T.to_csv(out / "clinical_variables.csv", index=False)
    return ["## 3. Clinical variables per cohort (scan level, % missing)", "",
            "Age is the only clinical model input. Time since surgery, radiotherapy and chemotherapy are used for "
            "stratified results and sensitivity analyses only (they follow the genotype and would leak the label).",
            "ALPTDG time point 2 = time point 1 + days between the scans; radiotherapy before the scan from \"Days "
            "from 1st scan to 1st RT start\", chemotherapy from \"Days from 1st chemo start to 1st scan\".", ""] \
        + md_table(T)


# -------------------------------------------------------------------------------------------- 4 counts per split
def counts(P, out):
    man = pd.read_csv(P["work"]["manifest"], dtype={"patient_key": str})
    pat = pd.read_csv(P["work"]["patients"])
    pc = man[["patient_id", "cohort"]].drop_duplicates().merge(pat[["patient_id", "subtype", "split"]], on="patient_id")
    pc["label"] = pc.subtype.map(SUB)
    t = pd.crosstab([pc.cohort, pc.split], pc.label, margins=True, margins_name="total")
    order = [c for c in [SUB[k] for k in (0, 1, 2, -1, -2)] if c in t.columns] + ["total"]
    t = t[order]
    mut = [c for c in (SUB[1], SUB[2], SUB[-1]) if c in t.columns]
    t.insert(1, "IDH-mutant (all)", t[mut].sum(1))
    t.to_csv(out / "idh_counts_per_split.csv")
    md = ["## 4. IDH-mutant and 1p/19q-codeleted patients per cohort and split", "",
          "Patients with at least one scan of the cohort (a linked patient counts in both cohorts). Excluded = no IDH "
          "status or genotype conflict (not in any split).", ""]
    md += md_table(t.reset_index())
    both = pat[pat.cohort_group == "both"]
    md += ["", f"Linked (paired) patients: {len(both)} ({both.subtype.map(SUB).value_counts().to_dict()}); held out: "
           f"{(both.split == 'heldout').sum()}"]
    return md


def main():
    P = paths()
    out = Path(P["work"]["manifest"]).parent / "audit"
    out.mkdir(parents=True, exist_ok=True)
    md = ["# Data checks before Gate 0", "",
          f"manifest {P['work']['manifest']}; split {P['work']['splits']} (frozen); see data_checks.py for the methods.",
          ""]
    for fn in (overlaps, clean_set, clinical_vars, counts):
        try:
            md += fn(P, out) + [""]
        except Exception as e:   # one failing check must not hide the others
            md += [f"## {fn.__name__}: FAILED ({type(e).__name__}: {e})", ""]
    (out / "data_checks.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print("\nwrote", out / "data_checks.md")


if __name__ == "__main__":
    main()
