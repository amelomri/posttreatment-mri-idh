"""POST HOC, read-only (follow-up 5, 30 Dec 2026). C1: unrounded mean |dp| behind the model-averaging comparison
(REVIEW_PREP_4 Tables P1-a / P1-e / P1-f; supplement Table S11). Expert vs automatic masks, first post-treatment
examination. Saved predictions only: no model, no fitting, no inference. No identifier is written.

Reproduction first (stops on any difference):
  R0 SHA-256 of every input (frozen files; follow-up 3 outputs against followup3/SHA256SUMS.txt);
  R1 RT-T + age ensemble and radiomics + age single refit, recomputed from the frozen predictions_all_conditions.csv
     with the follow-up 3 pairing: patients, mean |dp| (3 decimals), crossings, corrections and new errors of each cell
     equal REPORT_FINAL.md section 11;
  R2 the same values printed with 6 decimals equal the follow-up 3 files (p1a_individual_deep_final.csv,
     p1b2_radiomics_folds_stability.csv);
  R3 the pooled between-model difference (radiomics + age minus arm A, common patients, independent masks) equals
     REPORT_FINAL.md: 0.107.
Radiomics + age 5-fold ensemble: follow-up 3 did not save the per-patient predictions of the 5 refitted fold models,
and refitting them would be training (not allowed in this follow-up). Its mean |dp| is therefore read from
p1b2_radiomics_folds_stability.csv as written (6 decimals, i.e. +/- 5e-7), and gap 2 carries that bound.
  ~/venvs/gate0/bin/python -I -B c1_model_averaging.py <out_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common5 as C  # noqa: E402
from p1a_individual_deep import pair, point  # noqa: E402  (follow-up 3, unchanged)

Q3, RAD = C.Q3, C.RAD
CELLS = [("pooled", "indep", 168), ("heldout", "indep", 46), ("ucsd", "indep", 122), ("heldout", "auto", 27)]
NAMES = {"pooled": "pooled (168)", "heldout": "held-out (46)", "ucsd": "external (122)"}
REPNAME = {"armA": "arm A", RAD: "radiomics + age (nested)"}


def report_cells(rep, coh, srcm):
    rows = Q3.block(rep, f"### {Q3.COH[coh]}, {Q3.MAIN}: {Q3.SRCN[srcm]} masks")
    out = {}
    for r in rows:
        c = [x.strip() for x in r.strip().strip("|").split("|")]
        if len(c) == 11:
            out[c[0]] = dict(n=int(c[1].split()[0]), dp=c[6].split()[0], crossings=int(c[7]), corrections=int(c[8]),
                             new_errors=int(c[9]))
        elif len(c) == 3:
            out["between: " + c[0]] = c[2].split()[0]
    return out


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    checks = {}
    C.check_frozen()
    f3s = C.followup3_sums()
    P1A = C.src(C.F3 / "p1a_individual_deep_final.csv", f3s["p1a_individual_deep_final.csv"])
    P1B2 = C.src(C.F3 / "p1b2_radiomics_folds_stability.csv", f3s["p1b2_radiomics_folds_stability.csv"])
    checks["R0_inputs_sha256"] = "all match"
    y, U = C.labels()
    thr_all = json.loads(Q3.THRF.read_text())["thresholds"]
    thr = {m: float(thr_all[m]["threshold"]) for m in ("armA", RAD)}
    P = pd.read_csv(Q3.PRED)
    sets = {"heldout": lambda X: X[X.set == "alptdg_heldout"],
            "ucsd": lambda X: X[(X.set == "ucsd") & X.patient_id.isin(U)],
            "pooled": lambda X: X[(X.set == "alptdg_heldout") | ((X.set == "ucsd") & X.patient_id.isin(U))]}
    rep = Q3.REPF.read_text().splitlines()
    A = pd.read_csv(P1A, dtype=str)
    B = pd.read_csv(P1B2, dtype=str)
    val, keep = {}, {}
    for coh, srcm, n in CELLS:
        rc = report_cells(rep, coh, srcm)
        for m in ("armA", RAD):
            k = pair(sets[coh](P[P.model == m]), y, srcm)
            r = point(*k, thr[m])
            want = rc[REPNAME[m]]
            got = dict(n=r["n"], dp=f"{r['mean_abs_dp']:.3f}", crossings=r["crossings"],
                       corrections=r["corrections"], new_errors=r["new_errors"])
            if got != want or r["n"] != n:
                C.stop(f"R1 {coh} {srcm} {m}: {got} vs REPORT_FINAL {want}")
            val[(coh, srcm, m)] = r["mean_abs_dp"]
            keep[(coh, srcm, m)] = k
            # R2
            if m == "armA":
                a = A[(A.model == "armA") & (A.unit == "ensemble (as reported)") & (A.cohort == coh) & (A.mask_source == srcm)]
            else:
                a = B[(B.unit == "final single refit (as reported)") & (B.cohort == coh) & (B.mask_source == srcm)]
            if len(a) != 1 or a.mean_abs_dp.iloc[0] != f"{r['mean_abs_dp']:.6f}":
                C.stop(f"R2 {coh} {srcm} {m}: {r['mean_abs_dp']:.6f} vs follow-up 3 {list(a.mean_abs_dp)}")
    checks["R1_REPORT_FINAL_section11_cells_reproduced"] = "8 of 8 (n, mean |dp| 3 decimals, crossings, corrections, new errors)"
    checks["R2_followup3_6_decimal_values_reproduced"] = "8 of 8"
    # R3 between-model difference, pooled, independent, common patients (frozen section_C rule)
    pa, _, ae, aa = keep[("pooled", "indep", "armA")]
    pr, _, re_, ra = keep[("pooled", "indep", RAD)]
    da = dict(zip(pa, np.abs(aa - ae)))
    com = [i for i, p in enumerate(pr) if p in da]
    paired = float(np.abs(ra - re_)[com].mean() - np.mean([da[pr[i]] for i in com]))
    want = report_cells(rep, "pooled", "indep")["between: radiomics + age (nested)"]
    if f"{paired:.3f}" != want or len(com) != 168:
        C.stop(f"R3 paired difference {paired} vs REPORT_FINAL {want}")
    checks["R3_REPORT_FINAL_pooled_paired_difference"] = f"{paired:.3f} = {want} on {len(com)} common patients"
    # 5-fold ensemble, as written by follow-up 3
    rows = []
    for coh, srcm, n in CELLS:
        e = B[(B.unit == "mean of the 5 fold models") & (B.cohort == coh) & (B.mask_source == srcm)]
        if len(e) != 1 or int(e.n.iloc[0]) != n:
            C.stop(f"5-fold ensemble row {coh} {srcm}")
        rows.append(dict(subset=NAMES[coh] if srcm == "indep" else "held-out out-of-fold masks (27)", n=n,
                         mask_source="independent" if srcm == "indep" else "eligible-fold (out-of-fold)",
                         rtt_age_ensemble_15=f"{val[(coh, srcm, 'armA')]:.6f}",
                         radiomics_age_single_refit=f"{val[(coh, srcm, RAD)]:.6f}",
                         radiomics_age_5fold_ensemble=e.mean_abs_dp.iloc[0],
                         rtt_age_ensemble_15_full=repr(val[(coh, srcm, "armA")]),
                         radiomics_age_single_refit_full=repr(val[(coh, srcm, RAD)])))
    T = pd.DataFrame(rows)
    T.to_csv(out / "c1_model_averaging.csv", index=False)
    rtt, ref = val[("pooled", "indep", "armA")], val[("pooled", "indep", RAD)]
    ens = float(T.radiomics_age_5fold_ensemble.iloc[0])
    g1 = ref - rtt
    g2, g2lo, g2hi = ens - rtt, ens - 5e-7 - rtt, ens + 5e-7 - rtt
    red = lambda g: 100 * (1 - g / g1)  # noqa: E731
    gaps = dict(gap1_refit_minus_rtt=g1, gap1_6dp=f"{g1:.6f}", gap1_3dp=f"{g1:.3f}", gap1_rounds_to_0_107=f"{g1:.3f}" == "0.107",
                gap1_equals_paired_difference=abs(g1 - paired) < 1e-12,
                gap2_ens5_minus_rtt=g2, gap2_6dp=f"{g2:.6f}", gap2_bounds=[g2lo, g2hi],
                gap2_3dp=f"{g2:.3f}", gap2_rounds_to_0_037=f"{g2lo:.3f}" == f"{g2hi:.3f}" == "0.037",
                reduction_percent_1dp=f"{red(g2):.1f}", reduction_bounds_1dp=[f"{red(g2hi):.1f}", f"{red(g2lo):.1f}"],
                from_rounded_means_3dp=dict(gap1=f"{round(ref, 3) - round(rtt, 3):.3f}", gap2=f"{round(ens, 3) - round(rtt, 3):.3f}"))
    (out / "c1_gaps.json").write_text(json.dumps(gaps, indent=1))
    (out / "c1_checks.json").write_text(json.dumps(dict(checks=checks, sources=C.SOURCES), indent=1))
    print(json.dumps(checks, indent=1))
    print(T.drop(columns=["rtt_age_ensemble_15_full", "radiomics_age_single_refit_full"]).to_string(index=False))
    print(json.dumps(gaps, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
