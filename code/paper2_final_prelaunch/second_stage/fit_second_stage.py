"""Frozen addendum of 7 December 2026 (SHA-256 53a1d9cf...), items 2.1 and 2.2: second-stage models of E and K-c,
fitted ONCE on the 189 development patients (visit 1), before any held-out access. Development data only (Mac).

Inputs (development only):
  deterministic pass c predictions detinf_predictions.csv (expert masks, visit 1, mean over seeds 0-2 per examination)
  Gate 0 age_dev.parquet (age), strata_dev.parquet (since_surgery_days), labels_dev.csv (idh_binary)
Settings (addendum 2.1): StandardScaler + LogisticRegression (sklearn defaults, max_iter 1000); time since surgery
imputed with the development median.
Models:
  E_model1          age + tss
  E_model2_primary  age + tss + imaging-only score             (primary E line)
  E_secondary_armA  age + tss + arm A score                    (secondary E line, addendum 2.2)
  Kc_age            age
  Kc_age_imaging    age + imaging-only score
Check before saving: the 5-fold cross-fitting of the development analysis (amend_analyses.py analysis_E / analysis_K) is
recomputed with the same inputs and must reproduce the reported development values (AUROC 0.788, 0.872, 0.881; NRI 1.125).
Run: ~/venvs/gate0/bin/python -I fit_second_stage.py --out <empty folder>"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

H = Path.home()
DET = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv"
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
LAB = H / "paper2_amend_bundle/inputs/labels_dev.csv"
EXPECT = {"E_model1": 0.788, "E_model2_primary": 0.872, "E_secondary_armA": 0.881, "Kc_nri_total": 1.125}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def pipe():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=False)

    P = pd.read_csv(DET)
    P = P[(P.condition == "expert") & (P.visit == 1) & P.variant.isin(["imaging_only", "armA"])]
    P = P.groupby(["variant", "base_scan", "patient_id", "fold"]).p_mut.mean().reset_index()   # mean over seeds
    W = P.pivot_table(index=["base_scan", "patient_id", "fold"], columns="variant", values="p_mut").reset_index()
    W = W.rename(columns={"imaging_only": "s_imaging_only", "armA": "s_armA"})
    T = pd.read_parquet(G0 / "strata_dev.parquet")[["scan_id", "since_surgery_days"]]
    A = pd.read_parquet(G0 / "age_dev.parquet")[["scan_id", "age"]]
    X = W.merge(T, left_on="base_scan", right_on="scan_id", how="left").drop(columns="scan_id") \
         .merge(A, left_on="base_scan", right_on="scan_id", how="left").drop(columns="scan_id")
    L = pd.read_csv(LAB)
    X["y"] = X.patient_id.map(dict(zip(L.patient_id, L.idh_binary))).astype(int)
    X = X.sort_values("patient_id").reset_index(drop=True)
    assert len(X) == 189 and X.patient_id.is_unique, len(X)
    assert X[["s_imaging_only", "s_armA", "age"]].notna().all().all(), "missing score or age"
    y = X.y.to_numpy()

    # ---- check: development cross-fitting reproduces the reported values (same inputs, same procedure)
    cf = {k: np.full(len(X), np.nan) for k in ["E_model1", "E_model2_primary", "E_secondary_armA", "Kc_age",
                                                "Kc_age_imaging"]}
    feats = {"E_model1": ["age", "tss"], "E_model2_primary": ["age", "tss", "s_imaging_only"],
             "E_secondary_armA": ["age", "tss", "s_armA"], "Kc_age": ["age"], "Kc_age_imaging": ["age", "s_imaging_only"]}
    for k in range(5):
        tr, te = (X.fold != k).to_numpy(), (X.fold == k).to_numpy()
        Z = X.assign(tss=X.since_surgery_days.fillna(X.loc[tr, "since_surgery_days"].median()))
        for m, cols in feats.items():
            cf[m][te] = pipe().fit(Z.loc[tr, cols], y[tr]).predict_proba(Z.loc[te, cols])[:, 1]
    e, ne = y == 1, y == 0
    up, dn = cf["Kc_age_imaging"] > cf["Kc_age"], cf["Kc_age_imaging"] < cf["Kc_age"]
    got = {m: round(roc_auc_score(y, cf[m]), 3) for m in ["E_model1", "E_model2_primary", "E_secondary_armA"]}
    got["Kc_nri_total"] = round(up[e].mean() - dn[e].mean() + dn[ne].mean() - up[ne].mean(), 3)
    ok = got == EXPECT
    print("reproduction of the development values:", got, "expected", EXPECT, "->", "OK" if ok else "MISMATCH")
    if not ok:
        sys.exit("STOP: the inputs do not reproduce the development values; nothing saved")

    # ---- final fits on all 189 development patients (addendum 2.1, 2.2)
    med = float(X.since_surgery_days.median())
    Z = X.assign(tss=X.since_surgery_days.fillna(med))
    info = {"written_by": "fit_second_stage.py", "addendum_sha256": "53a1d9cf24242b904d4429d8b7fbed7f25c20947a7c9fdead2385ca9539db649",
            "patients": int(len(X)), "idh_mutant": int(y.sum()), "visit": 1,
            "time_since_surgery": {"column": "since_surgery_days", "unit": "days", "imputation_median": med,
                                   "n_missing_in_development": int(X.since_surgery_days.isna().sum())},
            "score_definition": "development: out-of-fold deterministic pass c, expert masks, visit 1, mean over seeds 0-2; "
                                "held-out: mean P(IDH-mutant) of the 15 fold models (final ensemble), deterministic rule B",
            "settings": "StandardScaler + LogisticRegression(max_iter=1000), sklearn defaults otherwise",
            "versions": {"python": sys.version.split()[0], "sklearn": sklearn.__version__, "numpy": np.__version__,
                         "pandas": pd.__version__},
            "inputs_sha256": {str(DET): sha(DET), str(G0 / "strata_dev.parquet"): sha(G0 / "strata_dev.parquet"),
                              str(G0 / "age_dev.parquet"): sha(G0 / "age_dev.parquet"), str(LAB): sha(LAB)},
            "development_reproduction_check": {"got": got, "expected": EXPECT, "ok": ok},
            "models": {}}
    for m, cols in feats.items():
        p = pipe().fit(Z[cols], y)
        sc, lr = p.named_steps["standardscaler"], p.named_steps["logisticregression"]
        joblib.dump(p, out / f"{m}.joblib")
        info["models"][m] = {"features": cols, "scaler_mean": sc.mean_.tolist(), "scaler_scale": sc.scale_.tolist(),
                             "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0]),
                             "n_iter": int(lr.n_iter_[0]), "file": f"{m}.joblib"}
    X[["patient_id", "base_scan", "fold", "s_imaging_only", "s_armA", "age", "since_surgery_days"]] \
        .to_csv(out / "development_inputs_without_labels.csv", index=False)
    (out / "second_stage_models.json").write_text(json.dumps(info, indent=1))
    files = sorted(f for f in out.iterdir() if f.is_file())
    (out / "SHA256SUMS").write_text("".join(f"{sha(f)}  {f.name}\n" for f in files))
    for f in list(out.iterdir()):
        f.chmod(0o444)
    print("saved", out)
    print((out / "SHA256SUMS").read_text())


if __name__ == "__main__":
    main()
