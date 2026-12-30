"""POST HOC data check (review preparation, follow-up of 28 Dec 2026), Q1: time since surgery of UCSF-ALPTDG.
Read only. No model, no inference, no test. Nothing frozen is changed.

What it does
  1. Rebuilds the Gate 0 value since_surgery_days from the manifest with the frozen function
     radiogenomics.clinical.scan_clinical (= "Days from 1st surgery/DX  to 1st scan" + "Days from 1st scan to 2nd scan"
     at time point 2) and the frozen first-examination rule (lambda_gate0/g0/tables.py lines 58-62). Stops unless the
     rebuilt values equal the Gate 0 strata tables and the rebuilt first examinations equal scans.parquet.
  2. Compares the manifest value with the raw cell of the original clinical file (sheet "Clinical Info"). Stops on a
     difference.
  3. Flags implausible values among the analysed patients (development 189, held-out UCSF-ALPTDG 46): above 36,500 days,
     negative, exactly 0, above 20 years, missing, earlier than a second or third surgery that precedes scan 1
     (impossible), and treatment that started before the first surgery or diagnosis (unusual).
  4. For each flagged patient: raw inputs as day offsets, resection cavity on scan 1, lower bounds from other columns,
     the stratum used (frozen cut 729.56 days) and the stratum if missing or corrected, and whether the first
     examination would change (value set to missing, to 0 or to 100,000 days).
  5. UCSD-PTGBM: range checks of its own column (different definition).

Privacy: no identifier, no calendar date. Keys: D001-D189 (development, sorted identifiers), H.. (held-out; the same
mapping as REVIEW_PREP.md, i.e. sorted over the 133 held-out patients of the split), U001-U122 (UCSD-PTGBM, as before).
Values above 36,500 days are Excel date-time serial numbers (they encode a calendar date): they are never written;
the output says "withheld (date serial)".
Run: ~/venvs/gate0/bin/python -I -B q1_tss_check.py <out_dir>
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/src"))
from radiogenomics.clinical import scan_clinical  # noqa: E402  (frozen function, imported read-only)

RUN = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
MAN = RUN / "split/v2/manifest.csv"
SPLIT = RUN / "split/v2/patients.csv"
SCANS = RUN / "tables/scans.parquet"
STD = RUN / "tables/strata_dev.parquet"
STH = RUN / "tables/LOCKED_heldout_strata.parquet"
XL = H / "paper2_datacheck/alptdg/UCSF_PostopGlioma_Table S1 R1 V5.0_UNBLINDED_FINAL.xlsx"
G0SUMS = RUN / "checksums/SHA256SUMS_data"
LABDEV = H / "paper2_gate12_bundle/inputs/labels_dev.csv"
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv"
UXL = H / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
CODE = [H / "paper2_radiogenomics/src/radiogenomics/clinical.py", H / "paper2_radiogenomics/src/radiogenomics/cohorts.py",
        H / "paper2_radiogenomics/configs/cohorts.yaml", H / "paper2_radiogenomics/lambda_gate0/g0/tables.py",
        H / "paper2_datacheck/appendix_b/appendix_b.py"]

ALP = "UCSF-ALPTDG"
SERIAL = 36500.0                                   # above this: more than 100 years, an Excel date serial
YEARS20 = 7300.0
C_D = "Days from 1st surgery/DX  to 1st scan"
C_12 = "Days from 1st scan to 2nd scan"
C_RT = "Days from 1st scan to 1st RT start (neg = RT first)"
C_CH = "Days from 1st chemo start to 1st scan"
C_S2 = "Days from 1st scan to 2nd SX"
C_S3 = "Days from 1st scan to 3rd SX"
C_NS = "Number of surgeries"
C_DEATH = "Days from death to 1st scan"
C_PROG = "Days from 1st scan to next progression"
OTHER = [C_RT, C_CH, C_S2, C_S3, C_DEATH, C_PROG]
U_COL = "Days from Acquisition to Date of initial surgery, treatment or diagnosis"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else np.nan


def off(v):
    """day offset for the output: rounded to 0.1 day; date serials withheld"""
    if v is None or not np.isfinite(v):
        return ""
    return "withheld (date serial)" if abs(v) > SERIAL else f"{v:.1f}"


def tss_cut():
    m = re.search(r"^TSS_CUT\s*=\s*([0-9.]+)", PHASEB.read_text(), re.M)
    return float(m.group(1))


def first_exams(man):
    """frozen rule, lambda_gate0/g0/tables.py lines 58-62 (ALPTDG part)"""
    clin = scan_clinical(man).merge(man[["scan_id", "patient_id", "patient_key"]], on="scan_id")
    clin["tp"] = pd.to_numeric(clin.timepoint, errors="coerce").fillna(1)
    a = clin[clin.cohort == ALP].sort_values(["patient_id", "since_surgery_days", "tp", "scan_id"])
    return clin, a.groupby("patient_id").head(1).set_index("patient_id").scan_id.to_dict()


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    cut = tss_cut()
    checks = {}
    # ---- clinical file is the one Gate 0 used
    xl_sha = sha(XL)
    checks["clinical_file_in_gate0_checksums"] = xl_sha in G0SUMS.read_text()
    if not checks["clinical_file_in_gate0_checksums"]:
        sys.exit("STOP: the clinical file is not the one listed in the Gate 0 data checksums")
    # ---- manifest (by column name only; never printed)
    man = pd.read_csv(MAN, usecols=["scan_id", "patient_id", "patient_key", "cohort", "timepoint", "days_since_surgery",
                                    "days_scan1_to_scan2"], dtype={"patient_key": str})
    man = man[man.cohort == ALP].reset_index(drop=True)
    clin, fe = first_exams(man)
    S = pd.read_parquet(SCANS, columns=["scan_id", "patient_id", "cohort", "first_exam", "split"])
    S = S[S.cohort == ALP]
    frozen_fe = S[S.first_exam].set_index("patient_id").scan_id.to_dict()
    checks["first_exam_rebuilt_equals_frozen"] = fe == frozen_fe
    stv = pd.concat([pd.read_parquet(STD, columns=["scan_id", "since_surgery_days", "rt_before", "chemo_before",
                                                    "on_treatment"]),
                     pd.read_parquet(STH, columns=["scan_id", "since_surgery_days", "rt_before", "chemo_before",
                                                    "on_treatment"])]).set_index("scan_id")
    st, strv = stv.since_surgery_days, stv
    rb = clin.set_index("scan_id").since_surgery_days
    common = [s for s in st.index if s in rb.index]
    d = (st.loc[common] - rb.loc[common]).abs()
    checks["strata_rebuilt_equals_frozen"] = bool((d.fillna(0) < 1e-6).all() and (st.loc[common].isna() == rb.loc[common].isna()).all())
    checks["strata_rows_compared"] = len(common)
    if not (checks["first_exam_rebuilt_equals_frozen"] and checks["strata_rebuilt_equals_frozen"]):
        sys.exit(f"STOP: the frozen values are not reproduced: {checks}")
    # ---- raw clinical file
    wb = openpyxl.load_workbook(XL, data_only=False)
    ws = wb["Clinical Info"]
    hdr = [c.value for c in ws[1]]
    raw = {}
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[0] is not None:
            raw[str(int(float(r[0])))] = dict(zip(hdr, r))
    sc = wb["UCSF-LPTDG"]
    sh = [c.value for c in sc[1]]
    rc = {}
    for r in sc.iter_rows(min_row=2, values_only=True):
        if r[2] is not None:
            x = dict(zip(sh, r))
            rc[str(x["Full ID"]).strip()] = num(x.get("RC_Volume_Label4"))
    dic = {r[0]: r[1] for r in wb["Clinical_Dictionary"].iter_rows(values_only=True)}
    mk = man.drop_duplicates("patient_key").set_index("patient_key")
    diff_raw = [k for k in mk.index if k in raw and not (
        (np.isnan(num(raw[k][C_D])) and pd.isna(mk.loc[k, "days_since_surgery"])) or
        abs(num(raw[k][C_D]) - float(mk.loc[k, "days_since_surgery"])) < 1e-6)]
    checks["manifest_equals_raw_cell_patients"] = len(mk)
    checks["manifest_vs_raw_differences"] = len(diff_raw)
    if diff_raw:
        sys.exit("STOP: manifest values differ from the raw clinical cells")
    vals = np.array([num(r[C_D]) for r in raw.values()])
    checks["raw_column_all_numeric"] = bool(np.isfinite(vals).all())
    checks["raw_column_values_with_fraction_of_day"] = int(np.sum(np.abs(vals - np.round(vals)) > 1e-9))
    checks["raw_column_patients"] = len(vals)
    checks["raw_column_above_36500_all_patients"] = int(np.sum(vals > SERIAL))
    d12 = np.array([num(r[C_12]) for r in raw.values()])
    checks["days_scan1_to_scan2_min"] = float(np.nanmin(d12))
    checks["days_scan1_to_scan2_missing"] = int(np.isnan(d12).sum())
    # RT sign convention: RT value equal to minus the chemotherapy value (concurrent start) in how many patients
    rtch = [(num(r[C_RT]), num(r[C_CH])) for r in raw.values()]
    both = [(a, b) for a, b in rtch if np.isfinite(a) and np.isfinite(b) and abs(a) < SERIAL and abs(b) < SERIAL]
    checks["rt_equals_minus_chemo_within_1_day"] = int(sum(abs(a + b) <= 1 for a, b in both))
    checks["rt_and_chemo_both_present"] = len(both)
    # ---- analysed patients and keys
    Ld = pd.read_csv(LABDEV, usecols=["patient_id", "idh_binary"])
    ydev = {p: int(v) for p, v in zip(Ld.patient_id, Ld.idh_binary) if v in (0, 1)}
    pat = pd.read_csv(SPLIT, usecols=["patient_id", "idh", "split"])
    hel_all = pat[(pat.split == "heldout") & pat.idh.isin(["mutant", "wildtype"])]
    hkey = {p: f"H{i + 1:02d}" for i, p in enumerate(sorted(hel_all.patient_id))}      # same mapping as REVIEW_PREP
    P = pd.read_csv(PRED, usecols=["patient_id", "set"])
    hset = set(P[P.set == "alptdg_heldout"].patient_id)
    yhel = {p: int(i == "mutant") for p, i in zip(hel_all.patient_id, hel_all.idh) if p in hset}
    dkey = {p: f"D{i + 1:03d}" for i, p in enumerate(sorted(ydev))}
    checks["analysed_development"] = len(ydev)
    checks["analysed_heldout"] = len(yhel)
    checks["heldout_keys_used"] = sorted(hkey[p] for p in yhel)
    analysed = [(p, "development", ydev[p], dkey[p]) for p in sorted(ydev)] + \
               [(p, "heldout", yhel[p], hkey[p]) for p in sorted(yhel)]
    keys_of = man.groupby("patient_id").patient_key.agg(lambda s: sorted(set(s)))
    checks["patients_with_two_alptdg_identifiers"] = int((keys_of.apply(len) > 1).sum())
    checks["analysed_with_two_alptdg_identifiers"] = int(sum(len(keys_of[p]) > 1 for p, *_ in analysed))
    # first examination = time point 1 for every analysed patient?
    tp_of = man.set_index("scan_id").timepoint
    checks["analysed_first_exam_is_timepoint_1"] = int(sum(str(tp_of[fe[p]]) in ("1", "1.0") for p, *_ in analysed))
    # ---- flags
    rows, serial_other = [], []
    for p, coh, y, key in analysed:
        s1 = fe[p]
        k = man.set_index("scan_id").patient_key[s1]
        r = raw[k]
        v = float(st[s1])
        D, R12, RT, CH, S2, S3 = (num(r[c]) for c in (C_D, C_12, C_RT, C_CH, C_S2, C_S3))
        for c in OTHER:
            x = num(r[c])
            if np.isfinite(x) and abs(x) > SERIAL:
                var = {C_RT: "rt_before", C_CH: "chemo_before"}.get(c)
                serial_other.append(dict(
                    key=key, cohort=coh, idh="mutant" if y == 1 else "wildtype", column=c,
                    sign_of_value="negative" if x < 0 else "positive",
                    frozen_variable=var or "not used by any analysis",
                    frozen_value_at_visit1=strv.loc[s1, var] if var else "",
                    used_in=("Table S5 (post hoc treatment strata); value stored as known although the date is "
                             "blank" if var else "none"),
                    on_treatment_at_scan1=strv.loc[s1, "on_treatment"]))
        firm = max([x for x in (S2, S3) if np.isfinite(x) and 0 < x < SERIAL], default=np.nan)
        prob = max([x for x in (CH, -RT if np.isfinite(RT) else np.nan) if np.isfinite(x) and 0 < x < SERIAL],
                   default=np.nan)
        flags = []
        if not np.isfinite(v):
            flags.append("missing")
        elif v > SERIAL:
            flags.append("above_36500_days")
        elif v < 0:
            flags.append("negative")
        elif v == 0:
            flags.append("exactly_0")
        elif v > YEARS20:
            flags.append("above_20_years")
        if np.isfinite(v) and 0 <= v <= SERIAL and np.isfinite(firm) and v < firm:
            flags.append("earlier_than_a_later_surgery")
        if np.isfinite(v) and 0 <= v <= SERIAL and np.isfinite(prob) and v < prob:
            flags.append("treatment_before_first_surgery_or_diagnosis")
        if not flags:
            continue
        # cause (one per patient; evidence in the report)
        if "above_36500_days" in flags:
            same = [c for c in OTHER if np.isfinite(num(r[c])) and abs(abs(num(r[c])) - v) < 0.1]
            cause = ("missing date replaced by a default date (likely): the value is the Excel date-time serial of "
                     "scan 1, as if a blank first-surgery date were day 0" +
                     (f"; the same serial appears in: {', '.join(same)}" if same else ""))
        elif "negative" in flags:
            cause = ("UNSURE: not a pre-operative examination (resection cavity on scan 1" +
                     (f"; treatment started {prob:.1f} days before scan 1" if np.isfinite(prob) else "") +
                     "); a sign reversal or a wrong first-surgery date are possible; the file cannot decide")
        elif "above_20_years" in flags:
            cause = ("probably correct (long history): consistent with the other columns" +
                     (f" (a later surgery {firm:.1f} days before scan 1)" if np.isfinite(firm) else ""))
        elif "treatment_before_first_surgery_or_diagnosis" in flags:
            cause = (f"UNSURE: treatment started {prob - v:.1f} days before the recorded first surgery or diagnosis "
                     "(unusual; neoadjuvant treatment or a date error are both possible); value kept")
        else:
            cause = "UNSURE"
        used = "none (missing)" if not np.isfinite(v) else (f"<= {cut:.2f} d" if v <= cut else f"> {cut:.2f} d")
        if "above_36500_days" in flags or "negative" in flags:
            if np.isfinite(firm) and firm > cut:
                corr = f"> {cut:.2f} d (certain: lower bound {firm:.1f} d from a later surgery before scan 1)"
            elif np.isfinite(prob) and prob > cut:
                corr = f"> {cut:.2f} d (probable: treatment started {prob:.1f} d before scan 1)"
            else:
                lb = np.nanmax([firm, prob]) if np.isfinite(firm) or np.isfinite(prob) else np.nan
                corr = "UNSURE" + (f" (lower bound {lb:.1f} d, below the cut)" if np.isfinite(lb) else "")
        else:
            corr = "unchanged (value not corrected)"
        # first examination under other values of this patient's column
        res = {}
        for lab, newv in (("missing", np.nan), ("0", 0.0), ("100000", 1e5)):
            m2 = man.copy()
            m2.loc[m2.patient_key == k, "days_since_surgery"] = newv
            res[lab] = first_exams(m2)[1][p] == s1
        rows.append(dict(
            key=key, cohort=coh, idh="mutant" if y == 1 else "wildtype", flag=";".join(flags),
            value_used_days=off(v), raw_days_1st_surgery_or_dx_to_scan1=off(D), raw_days_scan1_to_scan2=off(R12),
            raw_days_scan1_minus_rt_start=off(RT), raw_days_chemo_start_to_scan1=off(CH),
            raw_days_scan1_minus_2nd_surgery=off(S2), raw_days_scan1_minus_3rd_surgery=off(S3),
            raw_number_of_surgeries="" if not np.isfinite(num(r[C_NS])) else int(num(r[C_NS])),
            resection_cavity_on_scan1="yes" if rc.get(f"{k}_time1", 0) and rc.get(f"{k}_time1", 0) > 0 else "no",
            lower_bound_firm_days=off(firm), lower_bound_probable_days=off(prob), likely_cause=cause,
            stratum_used=used, stratum_if_missing="none (in neither stratum)" if np.isfinite(v) else used,
            stratum_if_corrected=corr,
            first_exam_changed="no" if all(res.values()) else "YES",
            first_exam_note=("same examination (time point 1) with the value missing, 0 or 100,000 days: time point 2 "
                             "= time point 1 + a positive interval, one UCSF-ALPTDG identifier")
            if all(res.values()) else f"changes: {res}"))
    # ---- UCSD-PTGBM (its own definition; never used for the first scan, which is time point _01)
    excl = re.findall(r'U\.patient_id != "([^"]+)"', PHASEB.read_text())
    U = pd.read_csv(APPB, usecols=["patient_id", "idh", "idh_src", "first_scan"])
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    ukey = {p: f"U{i + 1:03d}" for i, p in enumerate(sorted(U.patient_id))}
    X = pd.read_excel(UXL, "Cinical info", usecols=lambda c: str(c).strip() in ("ID", U_COL)).dropna(how="all")
    X.columns = [str(c).strip() for c in X.columns]
    rawu = X[U_COL]
    X["v"] = -pd.to_numeric(rawu, errors="coerce")
    X["pt"], X["tp"] = X.ID.str.split("_").str[0], X.ID.str.split("_").str[1]
    nonmono = sum(int((np.diff(g.sort_values("tp").v.dropna().to_numpy()) <= 0).any())
                  for _, g in X.groupby("pt") if g.v.notna().sum() > 1)
    fv = U.first_scan.map(X.set_index("ID").v)
    uc = dict(rows_all_timepoints=len(X), non_numeric_text=sorted(set(map(str, rawu[pd.to_numeric(rawu, errors="coerce").isna()
                                                                                       & rawu.notna()]))),
              n_non_numeric=int((pd.to_numeric(rawu, errors="coerce").isna() & rawu.notna()).sum()),
              all_rows_min=float(X.v.min()), all_rows_max=float(X.v.max()), all_rows_negative=int((X.v < 0).sum()),
              all_rows_zero=int((X.v == 0).sum()), all_rows_non_integer=int(((X.v.dropna() % 1) != 0).sum()),
              patients_with_2plus_values=int(sum(g.v.notna().sum() > 1 for _, g in X.groupby("pt"))),
              patients_not_increasing_over_timepoints=nonmono,
              first_scan_is_timepoint_01=int((U.first_scan.str.split("_").str[1] == "01").sum()),
              analysed=len(U), analysed_missing=int(fv.isna().sum()),
              analysed_missing_mutant=int(fv[U.idh == "mutant"].isna().sum()),
              analysed_missing_wildtype=int(fv[U.idh == "wildtype"].isna().sum()),
              analysed_zero=int((fv == 0).sum()), analysed_1_to_14_days=int(((fv > 0) & (fv <= 14)).sum()),
              analysed_negative=int((fv < 0).sum()), analysed_above_20_years=int((fv > YEARS20).sum()),
              analysed_max=float(fv.max()))
    for p, f, i in zip(U.patient_id, fv, U.idh):
        if f == 0:
            rows.append(dict(key=ukey[p], cohort="ucsd", idh=i, flag="exactly_0", value_used_days="0.0",
                             likely_cause=("UNSURE: acquisition on the day of the initial surgery, treatment or "
                                           "diagnosis (the definition mixes three events); not used in any frozen "
                                           "analysis"), stratum_used="not used (no UCSD strata)",
                             stratum_if_missing="not applicable", stratum_if_corrected="not applicable",
                             first_exam_changed="no",
                             first_exam_note="UCSD first scan = time point _01, not chosen by this column"))
    # ---- strata counts and medians
    dev_first = {p: float(st[fe[p]]) for p in ydev}
    flagged8 = [r for r in rows if r["cohort"] in ("development", "heldout") and
                any(f in r["flag"] for f in ("above_36500_days", "negative"))]
    kd = {v: k for k, v in dkey.items()}
    kh = {v: k for k, v in hkey.items()}
    out8 = {kd[r["key"]] for r in flagged8 if r["cohort"] == "development"}
    med_all = float(np.median(list(dev_first.values())))
    med_wo8 = float(np.median([v for p, v in dev_first.items() if p not in out8]))
    hel_first = {p: float(st[fe[p]]) for p in yhel}
    outh = {kh[r["key"]] for r in flagged8 if r["cohort"] == "heldout"}

    def strat(vals, y, drop):
        lo = [p for p, v in vals.items() if p not in drop and v <= cut]
        hi = [p for p, v in vals.items() if p not in drop and v > cut]
        return {f"<= {cut:.2f}": [len(lo), sum(y[p] for p in lo)], f"> {cut:.2f}": [len(hi), sum(y[p] for p in hi)]}

    strata = dict(cut_days=cut, development_median_frozen=med_all, development_median_7_values_missing=med_wo8,
                  development_frozen=strat(dev_first, ydev, set()),
                  development_7_values_missing=strat(dev_first, ydev, out8),
                  heldout_frozen=strat(hel_first, yhel, set()), heldout_1_value_missing=strat(hel_first, yhel, outh),
                  note="[n patients, n IDH-mutant] per stratum")
    # ---- write
    cols = ["key", "cohort", "idh", "flag", "value_used_days", "raw_days_1st_surgery_or_dx_to_scan1",
            "raw_days_scan1_to_scan2", "raw_days_scan1_minus_rt_start", "raw_days_chemo_start_to_scan1",
            "raw_days_scan1_minus_2nd_surgery", "raw_days_scan1_minus_3rd_surgery", "raw_number_of_surgeries",
            "resection_cavity_on_scan1", "lower_bound_firm_days", "lower_bound_probable_days", "likely_cause",
            "stratum_used", "stratum_if_missing", "stratum_if_corrected", "first_exam_changed", "first_exam_note"]
    T = pd.DataFrame(rows).reindex(columns=cols)
    T.to_csv(out / "tss_check.csv", index=False)
    so = pd.DataFrame(serial_other)
    so.to_csv(out / "date_serials_other_columns.csv", index=False)
    src = {str(f): sha(f) for f in [MAN, SPLIT, SCANS, STD, STH, XL, G0SUMS, LABDEV, PRED, PHASEB, APPB, UXL] + CODE}
    summ = dict(checks=checks, strata=strata, ucsd=uc,
                dictionary={k: dic.get(k) for k in ("Days from 1st surgery/DX to 1st scan", C_12,
                                                     "Days from 1st scan to 2nd SX", C_CH, C_RT, "Number of surgeries")},
                date_serials_in_other_columns_analysed=so.to_dict("records"),
                flag_counts=T.groupby(["cohort", "flag"]).size().reset_index().values.tolist(), sources=src)
    (out / "q1_summary.json").write_text(json.dumps(summ, indent=1, default=str))
    print(json.dumps(dict(checks=checks, strata=strata, ucsd=uc), indent=1, default=str))
    print(T.drop(columns=["likely_cause", "first_exam_note"]).to_string(index=False))
    print(so.to_string(index=False) if len(so) else "no date serials in other columns")


if __name__ == "__main__":
    main(sys.argv[1])
