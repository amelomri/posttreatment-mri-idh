"""Supervisors' clarification 1c (6 December 2026). Mac only, existing development predictions; nothing re-run on a GPU.
Section C with the independent-model masks, as reported and WITHOUT the one examination whose independent mask failed
QC (UCSF-ALPTDG__PID0213_time1 = PID0805 visit 1: empty mask, 0 lesion voxels < masks.min_lesion_voxels 100). The
patient keeps every expert-mask analysis; only its independent-mask condition rows (and the D error row) are dropped,
so the comparison stays paired. Thresholds are unchanged (amend_analyses.thresholds uses the expert condition only).
Same functions as the report (amend_analyses.analysis_C / analysis_D). Also the exact McNemar p of expert vs automatic
classification (binomial test on the discordant pairs, as report_stage6.py) for both mask sources.
Checks (abort, nothing written): the "as reported" C and D lines equal REPORT_AMEND_DEV.md line by line; D is
unchanged by the exclusion; the McNemar discordant counts equal the corrections / new errors of the report.
  python qc_sensitivity_indep.py --deep <pass c detinf_predictions.csv> --deep-indep <pass d detinf_predictions.csv> \
      --rad <stage-6 rq3_radiomics_predictions.csv> <FINAL/rq3_radiomics_predictions_indep.csv> \
      --errors <pass c detinf_errors.csv> <pass d detinf_errors.csv> --qc <nnU-Net run>/masks_indep/qc_indep.csv \
      --report <FINAL/REPORT_AMEND_DEV.md> --out <FINAL>"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

import amend_analyses as AA

QC_FAIL = "UCSF-ALPTDG__PID0213_time1"
MODELS = ("armA", AA.RAD, AA.VOL, "armC", "robust")


def mcnemar(P, y, src):
    """per model: (new errors, corrections, exact McNemar p), patients as in analysis_C"""
    out = {}
    for m in MODELS:
        X = AA.wide(P, m, 1, y, AA.thresholds(P, m, y))
        ek = "expert_indep_pass" if src == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
        e, u = X[X.condition == ek].set_index("patient_id"), X[X.condition == src].set_index("patient_id")
        pid = sorted(set(e.index) & set(u.index))
        yy = np.array([y[p] for p in pid])
        e_ok, u_ok = e.loc[pid, "cls"].to_numpy() == yy, u.loc[pid, "cls"].to_numpy() == yy
        n01, n10 = int((e_ok & ~u_ok).sum()), int((~e_ok & u_ok).sum())
        out[m] = (n01, n10, 1.0 if n01 + n10 == 0 else binomtest(n01, n01 + n10, 0.5).pvalue)
    return out


def rows(md):
    return [l for l in md if l.startswith("| ") and not l.startswith("| model")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep", nargs="+", required=True)
    ap.add_argument("--deep-indep", nargs="+", required=True)
    ap.add_argument("--rad", nargs="+", required=True)
    ap.add_argument("--errors", nargs="+", required=True)
    ap.add_argument("--qc", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    a.shuffled_labels = None
    P, E, y = AA.load(a)
    rep = Path(a.report).read_text().splitlines()
    bad = []
    C_auto, C_ind = AA.analysis_C(P, y, ["auto"]), AA.analysis_C(P, y, ["indep"])
    D_all = AA.analysis_D(P, E, y)
    bad += [f"C as reported: {l}" for l in rows(C_auto) + rows(C_ind) if l not in rep]
    bad += [f"D as reported: {l}" for l in rows(D_all) if l not in rep]
    # the exclusion: independent-mask conditions of the failed examination only
    drop = (P.base_scan == QC_FAIL) & P.condition.str.startswith("indep")
    assert set(P[drop].visit) == {1} and set(P[drop].patient_id) == {"PID0805"}, "unexpected rows for the failed examination"
    P2 = P[~drop]
    E2 = E[~((E.scan_id == QC_FAIL) & (E.source == "indep"))]
    C_ind2, D2 = AA.analysis_C(P2, y, ["indep"]), AA.analysis_D(P2, E2, y)
    bad += [] if rows(D2) == rows(D_all) else ["D changes when the failed examination is dropped"]
    mc = {"auto": mcnemar(P, y, "auto"), "indep": mcnemar(P, y, "indep"), "indep2": mcnemar(P2, y, "indep")}
    for key, md in (("auto", C_auto), ("indep", C_ind), ("indep2", C_ind2)):
        for l in rows(md)[:5]:
            c = [x.strip() for x in l.strip("|").split("|")]
            n01, n10, _ = mc[key][c[0]]
            if (int(c[8]), int(c[9])) != (n10, n01):
                bad.append(f"McNemar counts differ from the table ({key}, {c[0]})")
    if bad:
        raise SystemExit("CHECK FAILED (not written):\n  " + "\n  ".join(bad))
    q = pd.read_csv(a.qc)
    d = pd.to_numeric(q.dice_whole_vs_expert)
    k = q.scan_id != QC_FAIL
    dice = lambda x: f"median {x.median():.3f} (IQR {x.quantile(.25):.3f} to {x.quantile(.75):.3f}; n = {len(x)})"  # noqa: E731
    f = AA.f3
    md = ["# Section C with the independent-model masks, without the examination that failed QC (clarification 1c)", "",
          f"Failed QC: {QC_FAIL} (patient PID0805, IDH-wildtype, visit 1): the independent nnU-Net mask is empty (0 lesion "
          "voxels; QC requires >= 100). Here PID0805 is removed from the independent-mask comparison only (its "
          "independent-mask condition rows); expert-mask analyses keep all 189 patients; thresholds unchanged. "
          "Development patients only; existing deterministic predictions (passes c and d) and radiomics predictions; "
          "same code as REPORT_AMEND_DEV.md (amend_analyses.analysis_C / analysis_D), whose lines are reproduced "
          "exactly before the exclusion (checked). Section D: unchanged (the examination has no missed or false enhancing "
          "component; checked). Eligible-fold masks: unaffected (PID0805 is not one of the 94 segmentation-eligible "
          "patients). Sections E, J, K-c and the region ablation use expert masks: unaffected.", "",
          "## As reported (189 patients)", ""] + C_ind[2:] + \
         ["## Without the failed examination (188 patients)", ""] + C_ind2[2:] + \
         ["## Exact McNemar test, expert vs automatic classification (binomial test on the discordant pairs)", "",
          "| model | eligible fold: new errors / corrections, p | independent, as reported: new errors / corrections, p | "
          "independent, without the failed examination: new errors / corrections, p |", "|---|---|---|---|"]
    for m in MODELS:
        md.append("| " + m + " | " + " | ".join(f"{mc[s][m][0]} / {mc[s][m][1]}, {f(mc[s][m][2], 3)}"
                                               for s in ("auto", "indep", "indep2")) + " |")
    md += ["", "## Independent-mask QC summary", "",
           f"- whole-lesion Dice vs expert, all 380 examinations: {dice(d)}",
           f"- without the failed examination: {dice(d[k])}", ""]
    out = Path(a.out) / "qc_sensitivity_indep.md"
    out.write_text("\n".join(md))
    print("checks passed: C and D as reported equal REPORT_AMEND_DEV.md; D unchanged by the exclusion; McNemar counts = "
          "corrections / new errors")
    print("\n".join(md))
    print("written", out)


if __name__ == "__main__":
    main()
