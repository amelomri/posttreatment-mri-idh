"""Part 1a (post hoc treatment strata, 20 Dec 2026): how the three treatment variables are coded in the sources.
Read-only. Prints only column names and distinct values with pooled counts (no IDs, no labels, no predictions,
nothing split by IDH). Run: ~/venvs/gate0/bin/python -I part1_inspect_coding.py"""
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
XLSX = H / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
SRC = ["days_scan1_to_rt", "days_chemo_to_scan1", "days_scan1_to_scan2", "on_tx_scan1", "on_tx_scan2"]


def nonnum(s):
    """distinct raw entries that are not numbers (they become 'unknown' in clinical.py)"""
    x = s.dropna().astype(str).str.strip()
    bad = x[pd.to_numeric(x, errors="coerce").isna()]
    return dict(bad.value_counts())


print("## UCSF-ALPTDG raw columns (split manifest, all ALPTDG scans pooled; columns read by name)")
man = pd.read_csv(G0 / "split/v2/manifest.csv", usecols=["cohort", "timepoint"] + SRC, dtype=str)
a = man[man.cohort == "UCSF-ALPTDG"]
print("scans:", len(a), "| time points:", dict(a.timepoint.value_counts()))
for c in SRC[:3]:
    print(f"{c}: blank {int(a[c].isna().sum())}; non-numeric entries {nonnum(a[c])}; zero {int((pd.to_numeric(a[c], errors='coerce') == 0).sum())}")
for c in SRC[3:]:
    print(f"{c}: distinct values {dict(a[c].fillna('<blank>').str.strip().value_counts())}")

print("\n## frozen Gate 0 strata tables (values written by clinical.py scan_clinical); levels only, pooled")
for f in ("strata_dev.parquet", "LOCKED_heldout_strata.parquet"):
    t = pd.read_parquet(G0 / "tables" / f, columns=["rt_before", "chemo_before", "on_treatment"])
    print(f, "rows", len(t), {c: dict(t[c].astype(str).value_counts()) for c in t.columns})

print("\n## UCSD-PTGBM clinical table: header row, treatment-related columns")
h = pd.read_excel(XLSX, sheet_name="Cinical info", nrows=0)
cols = [str(c).strip() for c in h.columns]
print("all columns:", len(cols))
for i, c in enumerate(cols, 1):
    if any(k in c.lower() for k in ("radiat", "rt", "chemo", "treat", "therap", "tx", "surg", "tmz", "temozol", "bev", "avastin")):
        print(f"  col {i}: {c!r}")
tc = [c for c in cols if any(k in c.lower() for k in ("radiat", "chemo", "treat", "therap", " tx", "tmz", "temozol"))]
u = pd.read_excel(XLSX, sheet_name="Cinical info", usecols=lambda c: str(c).strip() in tc, dtype=str)
u.columns = [str(c).strip() for c in u.columns]
print("rows (time points):", len(u))
for c in u.columns:
    n = pd.to_numeric(u[c].str.strip(), errors="coerce")
    if n.notna().sum() >= 0.5 * u[c].notna().sum() and u[c].notna().any():
        print(f"{c!r}: numeric; blank {int(u[c].isna().sum())}; non-numeric entries {nonnum(u[c])}; "
              f"<0 {int((n < 0).sum())}, =0 {int((n == 0).sum())}, >0 {int((n > 0).sum())}")
    else:
        print(f"{c!r}: distinct values {dict(u[c].fillna('<blank>').str.strip().value_counts())}")
