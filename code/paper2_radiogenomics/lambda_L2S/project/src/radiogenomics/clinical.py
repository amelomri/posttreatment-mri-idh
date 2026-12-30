"""Per-scan clinical variables (PREREGISTRATION.md "Clinical variables").

Age at the scan is the only clinical MODEL INPUT (age-only baseline, age + radiomics, and the age input of the deep
models). Treatment variables (time since surgery, radiotherapy, chemotherapy, treatment at the scan) are chosen
according to the genotype (e.g. IDH-mutant low-grade tumours are often watched or treated later) and would leak the
label: they are used ONLY for stratified results and sensitivity analyses. classical.py refuses them as features.

UCSF-PDGM scans are pre-operative and treatment-naive by definition: 0 days since surgery, no radiotherapy, no
chemotherapy. UCSF-ALPTDG time point 2 = time point 1 + "Days from 1st scan to 2nd scan".
"""
import numpy as np
import pandas as pd

# manifest columns that must never be model inputs (cohorts.yaml extra: treatment and outcome fields)
FORBIDDEN_INPUTS = {"days_since_surgery", "days_scan1_to_scan2", "days_scan1_to_rt", "chemo_type",
                    "days_chemo_to_scan1", "on_tx_scan1", "on_tx_scan2", "n_surgeries", "death_from_scan1", "os_days",
                    "dead", "eor", "mgmt_index", "mgmt", "grade", "diagnosis",
                    "since_surgery_days", "rt_before", "chemo_before", "on_treatment"}

AGE_MEAN, AGE_SD = 50.0, 15.0   # fixed scaling of the deep models' age input (no data-dependent statistics)


def _num(df, col):
    return pd.to_numeric(df[col], errors="coerce") if col in df else pd.Series(np.nan, index=df.index)


def _yes_no(cond, known):
    return np.where(~known, "unknown", np.where(cond, "yes", "no"))


def scan_clinical(man):
    """one row per scan: scan_id, cohort, timepoint, age, sex, since_surgery_days, rt_before, chemo_before,
    on_treatment (c chemo / rt / n none / unknown)"""
    m = man.copy()
    tp = pd.to_numeric(m.timepoint, errors="coerce").fillna(1)
    pre = (m.cohort == "UCSF-PDGM").to_numpy()
    d12 = _num(m, "days_scan1_to_scan2").where(tp == 2, 0.0)
    since = _num(m, "days_since_surgery") + d12
    rt = _num(m, "days_scan1_to_rt")
    ch = _num(m, "days_chemo_to_scan1")
    out = pd.DataFrame({"scan_id": m.scan_id, "cohort": m.cohort, "timepoint": m.timepoint,
                        "age": _num(m, "age"),
                        "sex": m["sex"].astype(str).str.strip().str[:1].str.upper().where(m["sex"].notna(), "")
                        if "sex" in m else ""})
    out["since_surgery_days"] = np.where(pre, 0.0, since)
    rt_known = rt.notna() & d12.notna()
    out["rt_before"] = np.where(pre, "no", _yes_no(rt < d12, rt_known))   # negative = RT before scan 1
    ch_known = ch.notna() & d12.notna()
    out["chemo_before"] = np.where(pre, "no", _yes_no(ch + d12 > 0, ch_known))
    tx = np.where(tp == 2, m.get("on_tx_scan2", pd.Series("", index=m.index)),
                  m.get("on_tx_scan1", pd.Series("", index=m.index)))
    tx = pd.Series(tx, index=m.index).astype(str).str.strip().str.lower()
    out["on_treatment"] = np.where(pre, "n", np.where(tx.isin(["c", "rt", "n"]), tx, "unknown"))
    return out.reset_index(drop=True)


def check_inputs(columns):
    bad = sorted(set(columns) & FORBIDDEN_INPUTS)
    if bad:
        raise SystemExit(f"treatment / outcome variables {bad} must never be model inputs (they follow the genotype and "
                         "would leak the label; PREREGISTRATION.md). Use them for stratified results only.")
