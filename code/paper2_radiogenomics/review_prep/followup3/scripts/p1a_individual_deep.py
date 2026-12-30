"""POST HOC, descriptive (review preparation, follow-up 3 of 28 Dec 2026), P1.1: stability of the 15 INDIVIDUAL
RT-Transformer + age and imaging-only models on new patients, next to their 15-model ensembles (as reported) and the
single radiomics + age refit. Saved predictions only (frozen Phase A deep_predictions.csv, one row per fit); no
model, no inference, no fitting; nothing is chosen from it.

Reproduction first (stops on any difference):
  R1 the frozen follow-up-1 function q3_imaging_only_stability.final_part: REPORT_FINAL.md section 11 rows (main
     analysis, both mask sources, three cohorts) and the Table 3 cells, from predictions_all_conditions.csv;
  R2 the mean over the 15 fits of deep_predictions.csv equals the ensemble probabilities of predictions_all_conditions.csv
     (Phase B rule B) for arm A and imaging-only, every condition;
  R3 the pairing used below gives, for the ensembles and radiomics + age, the Table 3 cells again.
Measures per model (point values): mean |dp|, median |dp|, median |dlogit| (p clipped to [1e-6, 1 - 1e-6]),
crossings at the frozen threshold of the final model (arm A 0.3956, imaging-only, radiomics + age 0.4886) split into
corrections / new errors, AUROC expert / automatic. Visit 1. Cohorts as Table 3: held-out 46, UCSD-PTGBM 122,
pooled 168; masks: independent nnU-Net (main) and eligible-fold (out-of-fold) masks (secondary).
No identifier is written (keys H.., U... as REVIEW_PREP.md).
  ~/venvs/gate0/bin/python -I -B p1a_individual_deep.py <out_dir>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup/scripts"))
import q3_imaging_only_stability as Q3  # noqa: E402  (follow-up 1, unchanged; imports the frozen phaseb_lib)

PL, S = Q3.PL, Q3.S
RAD = Q3.RAD
PA = H / "paper2_final_results/L2/final_20261218_2210/shared/PHASE_A"
DEEPF = PA / "deep_predictions.csv"
EPS = 1e-6
VARS = ["armA", "imaging_only"]


def logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def pair(X, y, src):
    """the pairing of phaseb_lib.section_C (visit 1; expert condition of the same pass for independent masks)"""
    X = X[X.visit == 1]
    ek = "expert_indep_pass" if src == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
    e = X[X.condition == ek].set_index("patient_id")
    u = X[X.condition == src].set_index("patient_id")
    pid = sorted(set(e.index) & set(u.index) & set(y))
    return pid, np.array([y[p] for p in pid]), e.loc[pid, "p"].to_numpy(), u.loc[pid, "p"].to_numpy()


def point(pid, yy, pe, pa, thr):
    ce, ca = (pe >= thr).astype(int), (pa >= thr).astype(int)
    cr = ce != ca
    co = cr & (ca == yy)
    d = np.abs(pa - pe)
    return dict(n=len(pid), n_mut=int(yy.sum()), mean_abs_dp=float(d.mean()), median_abs_dp=float(np.median(d)),
                median_abs_dlogit=float(np.median(np.abs(logit(pa) - logit(pe)))), crossings=int(cr.sum()),
                corrections=int(co.sum()), new_errors=int((cr & ~co).sum()), auroc_expert=float(S.auc(yy, pe)),
                auroc_auto=float(S.auc(yy, pa)))


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    checks = {}
    _, _, _, y, key = Q3.final_part(checks)                               # R1 (stops otherwise)
    thr_all = json.loads(Q3.THRF.read_text())["thresholds"]
    thr = {m: float(thr_all[m]["threshold"]) for m in VARS + [RAD]}
    P = pd.read_csv(Q3.PRED)
    D = pd.read_csv(DEEPF)
    # R2: ensemble = mean over the 15 fits
    for v in VARS:
        Dv = D[D.variant == v]
        n = Dv.groupby("scan_id").size()
        m = Dv.groupby("scan_id").p_mut.mean()
        e = P[P.model == v].set_index("scan_id").p.reindex(m.index)
        diff = float(np.abs(m - e).max())
        checks[f"R2_{v}_ensemble_equals_mean_of_15_fits"] = dict(cells=int(len(m)), fits_per_cell=sorted(set(n)),
                                                                max_abs_diff=diff)
        if diff > 1e-12 or set(n) != {15}:
            sys.exit(f"STOP R2 {v}: {diff}")
    U = set(p for p in y if p in key and key[p].startswith("U"))
    sets = {"heldout": lambda X: X[X.set == "alptdg_heldout"],
            "ucsd": lambda X: X[(X.set == "ucsd") & X.patient_id.isin(U)],
            "pooled": lambda X: X[(X.set == "alptdg_heldout") | ((X.set == "ucsd") & X.patient_id.isin(U))]}
    rows = []
    # ensembles and radiomics + age, from the frozen predictions; R3
    for m in VARS + [RAD]:
        for coh, f in sets.items():
            for src in ("indep", "auto"):
                r = point(*pair(f(P[P.model == m]), y, src), thr[m])
                rows.append(dict(model=m, unit="ensemble (as reported)" if m != RAD else "single refit (as reported)",
                                 fold="", seed="", cohort=coh, mask_source=src, threshold=thr[m], **r))
                if src == "indep" and (m, coh) in Q3.TABLE3:
                    got = (round(r["mean_abs_dp"] + 1e-12, 3), r["corrections"], r["new_errors"])
                    if got != Q3.TABLE3[(m, coh)]:
                        sys.exit(f"STOP R3 {m} {coh}: {got} vs {Q3.TABLE3[(m, coh)]}")
    checks["R3_pairing_reproduces_table3_cells"] = True
    # the 15 individual models
    meta = ["scan_id", "condition", "patient_id", "set", "visit"]
    for v in VARS:
        for (fo, se), Dk in D[D.variant == v].groupby(["fold", "seed"]):
            X = Dk[meta + ["p_mut"]].rename(columns={"p_mut": "p"})
            for coh, f in sets.items():
                for src in ("indep", "auto"):
                    r = point(*pair(f(X), y, src), thr[v])
                    rows.append(dict(model=v, unit="individual fit", fold=int(fo), seed=int(se), cohort=coh,
                                     mask_source=src, threshold=thr[v], **r))
    R = pd.DataFrame(rows)
    R.to_csv(out / "p1a_individual_deep_final.csv", index=False, float_format="%.6f")
    # summary over the 15 fits
    ind = R[R.unit == "individual fit"]
    g = ind.groupby(["model", "cohort", "mask_source"])
    summ = g.agg(fits=("fold", "size"), mean_abs_dp_median=("mean_abs_dp", "median"),
                 mean_abs_dp_min=("mean_abs_dp", "min"), mean_abs_dp_max=("mean_abs_dp", "max"),
                 median_abs_dlogit_median=("median_abs_dlogit", "median"),
                 median_abs_dlogit_min=("median_abs_dlogit", "min"), median_abs_dlogit_max=("median_abs_dlogit", "max"),
                 crossings_median=("crossings", "median"), crossings_min=("crossings", "min"),
                 crossings_max=("crossings", "max"), corrections_total=("corrections", "sum"),
                 new_errors_total=("new_errors", "sum")).reset_index()
    ref = R[R.model == RAD].set_index(["cohort", "mask_source"])
    summ["radiomics_mean_abs_dp"] = [ref.loc[(c, s), "mean_abs_dp"] for c, s in zip(summ.cohort, summ.mask_source)]
    summ["fits_below_radiomics_mean_abs_dp"] = [
        int((ind[(ind.model == m) & (ind.cohort == c) & (ind.mask_source == s)].mean_abs_dp < ref.loc[(c, s), "mean_abs_dp"]).sum())
        for m, c, s in zip(summ.model, summ.cohort, summ.mask_source)]
    summ.to_csv(out / "p1a_individual_deep_summary.csv", index=False, float_format="%.6f")
    checks["run_seconds"] = round(time.time() - t0, 1)
    (out / "p1a_checks.json").write_text(json.dumps(checks, indent=1, default=str))
    print(json.dumps(checks, indent=1, default=str))
    print(summ[summ.mask_source == "indep"].to_string())


if __name__ == "__main__":
    main(sys.argv[1])
