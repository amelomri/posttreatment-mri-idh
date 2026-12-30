"""POST HOC re-analysis (review preparation, 28 Dec 2026). Reads saved files only; no model, no inference, no fitting.

B1: |delta logit| (expert -> independent automatic masks) next to |delta p|, for the five models of Table 3.
B2: distance of the expert-mask prediction from the frozen threshold (probability and logit scale).

Patients, models, visit, masks and thresholds follow the frozen Phase B code (lambda_final/mac/phase_b.py and
phaseb_lib.section_C): visit 1, condition "expert" vs "indep", held-out patients with IDH 0/1, UCSD-PTGBM analysed
set (measured IDH, minus the one patient excluded by phase_b.analysed_ucsd). The script first reproduces the Table 3
numbers (mean |dp|, crossings, corrections, new errors) and stops if any differs.

No patient identifier is written: each patient gets an anonymous key (H01.. held-out, U001.. UCSD-PTGBM) in the
sorted order of the identifiers of the source file. Labels are read by column name only and never printed.
Run: ~/venvs/gate0/bin/python -I -B b1_b2_logit_threshold.py <out_dir>
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
THRF = H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json"
SPLIT = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split/v2/patients.csv"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
MODELS = ["armA", "radiomics+age__nested", "volumetric+age__logreg", "armC", "robust"]
NAME = {"armA": "RT-Transformer + age", "radiomics+age__nested": "Radiomics + age (nested)",
        "volumetric+age__logreg": "Volumes + age", "armC": "RT-Transformer + SupCon", "robust": "Segmentation-robust"}
EPS = 1e-6
# Table 3 of the paper (main.tex, tab:stability): mean |dp| (3 decimals), corrections, new errors
TABLE3 = {("armA", "heldout"): (0.029, 2, 0), ("armA", "ucsd"): (0.036, 1, 2), ("armA", "pooled"): (0.034, 3, 2),
          ("radiomics+age__nested", "heldout"): (0.100, 1, 4), ("radiomics+age__nested", "ucsd"): (0.156, 17, 10),
          ("radiomics+age__nested", "pooled"): (0.140, 18, 14),
          ("volumetric+age__logreg", "heldout"): (0.066, 2, 0), ("volumetric+age__logreg", "ucsd"): (0.067, 3, 3),
          ("volumetric+age__logreg", "pooled"): (0.067, 5, 3),
          ("armC", "heldout"): (0.032, 0, 0), ("armC", "ucsd"): (0.035, 1, 3), ("armC", "pooled"): (0.035, 1, 3),
          ("robust", "heldout"): (0.022, 0, 0), ("robust", "ucsd"): (0.033, 0, 1), ("robust", "pooled"): (0.030, 0, 1)}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def labels():
    """held-out UCSF-ALPTDG and UCSD-PTGBM IDH (0/1), as phase_b.labels_heldout / analysed_ucsd"""
    pat = pd.read_csv(SPLIT, usecols=["patient_id", "idh", "split"])
    hel = pat[(pat.split == "heldout") & pat.idh.isin(["mutant", "wildtype"])]
    U = pd.read_csv(APPB, usecols=["patient_id", "idh", "idh_src"])
    excl = re.findall(r'U\.patient_id != "([^"]+)"', PHASEB.read_text())                   # frozen exclusion
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    y = {p: int(i == "mutant") for p, i in zip(hel.patient_id, hel.idh)}
    yu = {p: int(i == "mutant") for p, i in zip(U.patient_id, U.idh)}
    return y, yu, len(excl)


def summ(x):
    x = np.asarray(x, float)
    return dict(n=len(x), mean=x.mean(), median=np.median(x), q1=np.quantile(x, 0.25), q3=np.quantile(x, 0.75),
                iqr=np.quantile(x, 0.75) - np.quantile(x, 0.25), p90=np.quantile(x, 0.90), max=x.max())


def main(out):
    out = Path(out)
    thr_all = json.loads(THRF.read_text())["thresholds"]
    thr = {m: float(thr_all[m]["threshold"]) for m in MODELS}
    yh, yu, n_excl = labels()
    P = pd.read_csv(PRED)
    P = P[(P.visit == 1) & P.model.isin(MODELS) & P.condition.isin(["expert", "indep"])]
    key = {p: f"H{i + 1:02d}" for i, p in enumerate(sorted(yh))}
    key.update({p: f"U{i + 1:03d}" for i, p in enumerate(sorted(yu))})
    rows = []
    for cohort, setname, y in (("heldout", "alptdg_heldout", yh), ("ucsd", "ucsd", yu)):
        for m in MODELS:
            X = P[(P.set == setname) & (P.model == m)]
            e = X[X.condition == "expert"].set_index("patient_id").p
            u = X[X.condition == "indep"].set_index("patient_id").p
            pid = sorted(set(e.index) & set(u.index) & set(y))
            for p in pid:
                pe, pa = float(e[p]), float(u[p])
                ce, ca = int(pe >= thr[m]), int(pa >= thr[m])
                rows.append(dict(key=key[p], cohort=cohort, model=m, model_name=NAME[m], idh_mutant=y[p],
                                 threshold=thr[m], p_expert=pe, p_auto=pa, abs_dp=abs(pa - pe),
                                 logit_expert=float(logit(pe)), logit_auto=float(logit(pa)),
                                 abs_dlogit=float(abs(logit(pa) - logit(pe))),
                                 dist_thr_p=abs(pe - thr[m]), dist_thr_logit=float(abs(logit(pe) - logit(thr[m]))),
                                 class_expert=ce, class_auto=ca, crossed=int(ce != ca),
                                 crossing_type=("" if ce == ca else "correction" if ca == y[p] else "new error")))
    D = pd.DataFrame(rows)
    D = pd.concat([D, D.assign(cohort_pooled="pooled")], ignore_index=True)
    D["subset"] = np.where(D.get("cohort_pooled").eq("pooled"), "pooled", D.cohort)
    D = D.drop(columns=["cohort_pooled"])
    # ---- reproduction of Table 3 (stop on any difference)
    bad = []
    for (m, s), (mean3, co3, ne3) in TABLE3.items():
        X = D[(D.model == m) & (D.subset == s)]
        got = (round(X.abs_dp.mean() + 1e-12, 3), int((X.crossing_type == "correction").sum()),
               int((X.crossing_type == "new error").sum()))
        if got != (mean3, co3, ne3):
            bad.append((m, s, got, (mean3, co3, ne3)))
    if bad:
        sys.exit(f"Table 3 not reproduced: {bad}")
    n = D[D.model == "armA"].groupby("subset").size().to_dict()
    print(f"Table 3 reproduced (15/15 cells: mean |dp|, corrections, new errors); patients {n}; "
          f"frozen UCSD exclusions applied: {n_excl}")
    # ---- outputs
    order = ["key", "subset", "cohort", "model", "model_name", "idh_mutant", "threshold", "p_expert", "p_auto",
             "abs_dp", "logit_expert", "logit_auto", "abs_dlogit", "dist_thr_p", "dist_thr_logit", "class_expert",
             "class_auto", "crossed", "crossing_type"]
    per = D[D.subset != "pooled"][order].sort_values(["cohort", "model", "key"])
    per[[c for c in order if c not in ("dist_thr_p", "dist_thr_logit")]].to_csv(out / "logit_changes.csv",
                                                                                 index=False, float_format="%.6g")
    S = []
    for s in ("heldout", "ucsd", "pooled"):
        for m in MODELS:
            X = D[(D.model == m) & (D.subset == s)]
            a, b = summ(X.abs_dp), summ(X.abs_dlogit)
            S.append(dict(subset=s, model=m, model_name=NAME[m], n=a["n"],
                          **{f"dp_{k}": v for k, v in a.items() if k != "n"},
                          **{f"dlogit_{k}": v for k, v in b.items() if k != "n"},
                          crossings=int(X.crossed.sum())))
    S = pd.DataFrame(S)
    for s in ("heldout", "ucsd", "pooled"):
        i = S.subset == s
        for stat in ("mean", "median", "p90", "max"):
            S.loc[i, f"rank_dp_{stat}"] = S.loc[i, f"dp_{stat}"].rank(method="min").astype(int)
            S.loc[i, f"rank_dlogit_{stat}"] = S.loc[i, f"dlogit_{stat}"].rank(method="min").astype(int)
    S.to_csv(out / "logit_summary.csv", index=False, float_format="%.6g")
    T = D[order[:7] + ["p_expert", "dist_thr_p", "dist_thr_logit", "abs_dp", "abs_dlogit", "crossed",
                       "crossing_type"]]
    T[T.subset != "pooled"].sort_values(["cohort", "model", "key"]).to_csv(out / "threshold_distance.csv",
                                                                         index=False, float_format="%.6g")
    Q = []
    for s in ("heldout", "ucsd", "pooled"):
        for m in MODELS:
            X = D[(D.model == m) & (D.subset == s)]
            a, b = summ(X.dist_thr_p), summ(X.dist_thr_logit)
            c = X[X.crossed == 1]
            Q.append(dict(subset=s, model=m, model_name=NAME[m], n=a["n"],
                          **{f"distp_{k}": v for k, v in a.items() if k in ("median", "q1", "q3", "p90")},
                          **{f"distlogit_{k}": v for k, v in b.items() if k in ("median", "q1", "q3", "p90")},
                          n_within_0_05=int((X.dist_thr_p < 0.05).sum()), n_within_0_10=int((X.dist_thr_p < 0.10).sum()),
                          n_dp_gt_dist=int((X.abs_dp > X.dist_thr_p).sum()),
                          crossings=len(c), crossed_distp_median=(c.dist_thr_p.median() if len(c) else np.nan),
                          crossed_distp_max=(c.dist_thr_p.max() if len(c) else np.nan),
                          crossed_distlogit_median=(c.dist_thr_logit.median() if len(c) else np.nan)))
    pd.DataFrame(Q).to_csv(out / "threshold_distance_summary.csv", index=False, float_format="%.6g")
    src = {str(PRED): sha(PRED), str(THRF): sha(THRF), str(SPLIT): sha(SPLIT), str(APPB): sha(APPB),
           str(PHASEB): sha(PHASEB)}
    (out / "b1_b2_sources.json").write_text(json.dumps(src, indent=1))
    print("written: logit_changes.csv, logit_summary.csv, threshold_distance.csv, threshold_distance_summary.csv")


if __name__ == "__main__":
    main(sys.argv[1])
