"""POST HOC SENSITIVITY (review preparation, follow-up of 28 Dec 2026), Q1 item 4c: second-stage model E model 1
(age + time since surgery) and, for context, E model 2 (+ imaging-only score), with implausible time-since-surgery
values set to missing. CPU only; frozen models and files are read, never changed. Descriptive; no decision follows.

Procedure = the frozen code:
  development: 5-fold cross-fitting, time since surgery imputed with the training-fold median
               (lambda_amend/mac/amend_analyses.py analysis_E lines 225-248; fit_second_stage.py lines 54-79);
  held-out:    one fit on all 189 development patients, time since surgery imputed with the development median
               (fit_second_stage.py lines 89-106), applied to the 46 held-out patients (15-model ensemble scores,
               phase_b.py e_kc_block lines 575-596), missing values imputed with the development median;
  AUROC 95% CI: g12.stats bootstrap, 2,000 resamples stratified by IDH, seed 2026 (phaseb_lib.py line 19).
Checks before any sensitivity value: (1) the frozen development values 0.788 / 0.872 / +0.084 and their CIs are
reproduced; (2) a refit on the frozen inputs gives the same held-out predictions as the frozen joblib models;
(3) the frozen held-out values 0.943 / 0.915 / -0.028 and their CIs are reproduced. Stops otherwise.
Scenarios:
  frozen     values as used;
  A_8_missing  the 8 values of Q1 set to missing (6 above 36,500 days, 2 negative; 7 development, 1 held-out);
  B_6_missing  only the 6 date-serial values set to missing (development only).
  Corrected values: not computed, the correct values are not known (Q1).
Run: ~/venvs/gate0/bin/python -I -B q1_e_model1_sensitivity.py <out_dir>
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_amend"))
from g12 import stats as S  # noqa: E402  (frozen statistics module, read-only)

B, SEED = 2000, 2026
DET = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv"
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
LAB = H / "paper2_amend_bundle/inputs/labels_dev.csv"
SPLIT = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split/v2/patients.csv"
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
SECOND = H / "paper2_final_prelaunch/second_stage/frozen_20261210"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
CODE = [H / "paper2_radiogenomics/lambda_amend/mac/amend_analyses.py", H / "paper2_radiogenomics/lambda_amend/g12/stats.py",
        H / "paper2_final_prelaunch/second_stage/fit_second_stage.py", H / "paper2_radiogenomics/lambda_final/mac/phaseb_lib.py"]
FEATS = {"E_model1": ["age", "tss"], "E_model2_primary": ["age", "tss", "s_imaging_only"]}
EXPECT_DEV = {"E_model1": "0.788 (0.719 to 0.851)", "E_model2_primary": "0.872 (0.815 to 0.923)",
              "diff": "0.084 (0.035 to 0.139)", "delong": "0.0019"}
EXPECT_HEL = {"E_model1": "0.943 (0.871 to 0.994)", "E_model2_primary": "0.915 (0.816 to 0.985)",
              "diff": "-0.028 (-0.095 to 0.036)", "delong": "0.3908"}
SERIAL = 36500.0


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def pipe():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))


def fci(t):
    return f"{t[0]:.3f} ({t[1]:.3f} to {t[2]:.3f})"


def dev_table():
    """fit_second_stage.py lines 54-66; ordered by base_scan as in amend_analyses.load (groupby order)"""
    P = pd.read_csv(DET)
    P = P[(P.condition == "expert") & (P.visit == 1) & P.variant.isin(["imaging_only", "armA"])]
    P = P.groupby(["variant", "base_scan", "patient_id", "fold"]).p_mut.mean().reset_index()
    W = P.pivot_table(index=["base_scan", "patient_id", "fold"], columns="variant", values="p_mut").reset_index()
    W = W.rename(columns={"imaging_only": "s_imaging_only", "armA": "s_armA"})
    T = pd.read_parquet(G0 / "strata_dev.parquet")[["scan_id", "since_surgery_days"]]
    A = pd.read_parquet(G0 / "age_dev.parquet")[["scan_id", "age"]]
    X = W.merge(T, left_on="base_scan", right_on="scan_id", how="left").drop(columns="scan_id") \
         .merge(A, left_on="base_scan", right_on="scan_id", how="left").drop(columns="scan_id")
    L = pd.read_csv(LAB, usecols=["patient_id", "idh_binary"])
    X["y"] = X.patient_id.map(dict(zip(L.patient_id, L.idh_binary))).astype(int)
    X = X.sort_values("base_scan").reset_index(drop=True)
    assert len(X) == 189 and X.patient_id.is_unique
    return X


def crossfit(X, tss):
    y = X.y.to_numpy()
    out = {m: np.full(len(X), np.nan) for m in FEATS}
    for k in range(5):
        tr, te = (X.fold != k).to_numpy(), (X.fold == k).to_numpy()
        Z = X.assign(tss=tss.fillna(tss[tr].median()))
        for m, cols in FEATS.items():
            out[m][te] = pipe().fit(Z.loc[tr, cols], y[tr]).predict_proba(Z.loc[te, cols])[:, 1]
    return out


def summary(y, pr):
    idx = S.boot_idx(y, B, SEED)
    return {"E_model1": fci(S.auc_ci(y, pr["E_model1"], idx)), "E_model2_primary": fci(S.auc_ci(y, pr["E_model2_primary"], idx)),
            "diff": fci(S.auc_diff_ci(y, pr["E_model2_primary"], pr["E_model1"], idx)),
            "delong": f"{S.delong(y, pr['E_model2_primary'], pr['E_model1']):.4f}"}


def main(out):
    out = Path(out)
    cut = float(re.search(r"^TSS_CUT\s*=\s*([0-9.]+)", PHASEB.read_text(), re.M).group(1))
    X = dev_table()
    y = X.y.to_numpy()
    # ---- held-out inputs (phase_b.py e_kc_block)
    pat = pd.read_csv(SPLIT, usecols=["patient_id", "idh", "split"])
    yh = {p: int(i == "mutant") for p, i, s in zip(pat.patient_id, pat.idh, pat.split)
          if s == "heldout" and i in ("mutant", "wildtype")}
    P = pd.read_csv(PRED, usecols=["model", "base_scan", "condition", "patient_id", "set", "visit", "p"])
    Xh = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)]
    pid = sorted(set(Xh.patient_id) & set(yh))
    W = Xh.pivot_table(index=["patient_id", "base_scan"], columns="model", values="p").reset_index()
    W = W[W.patient_id.isin(pid)].sort_values("patient_id").reset_index(drop=True)
    sth = pd.read_parquet(G0 / "LOCKED_heldout_strata.parquet")
    agh = pd.read_parquet(G0 / "LOCKED_heldout_age.parquet")
    Wh = pd.DataFrame(dict(patient_id=W.patient_id, age=W.base_scan.map(dict(zip(agh.scan_id, agh.age))).astype(float),
                           tss_raw=W.base_scan.map(dict(zip(sth.scan_id, sth.since_surgery_days))).astype(float),
                           s_imaging_only=W["imaging_only"].astype(float)))
    yy = np.array([yh[p] for p in Wh.patient_id])
    assert len(Wh) == 46
    # ---- flagged patients (Q1): value of the analysed examination above 36,500 days or negative
    serial_dev = X.since_surgery_days > SERIAL
    neg_dev = X.since_surgery_days < 0
    neg_hel = Wh.tss_raw < 0
    flag = dict(dev_serial=int(serial_dev.sum()), dev_negative=int(neg_dev.sum()), heldout_negative=int(neg_hel.sum()),
                heldout_serial=int((Wh.tss_raw > SERIAL).sum()))
    if flag != dict(dev_serial=6, dev_negative=1, heldout_negative=1, heldout_serial=0):
        sys.exit(f"STOP: flagged values differ from Q1: {flag}")
    checks = {"flagged": flag}
    # ---- check 1: development values
    got = summary(y, crossfit(X, X.since_surgery_days))
    checks["development_reproduced"] = got == EXPECT_DEV
    checks["development_got"] = got
    if not checks["development_reproduced"]:
        sys.exit(f"STOP: development values not reproduced: {got}")
    # ---- check 2: a refit on the frozen inputs equals the frozen joblib models
    med0 = float(X.since_surgery_days.median())
    Z0 = X.assign(tss=X.since_surgery_days.fillna(med0))
    Zh0 = Wh.assign(tss=Wh.tss_raw.fillna(cut))
    maxdiff = {}
    for m, cols in FEATS.items():
        a = joblib.load(SECOND / f"{m}.joblib").predict_proba(Zh0[cols])[:, 1]
        b = pipe().fit(Z0[cols], y).predict_proba(Zh0[cols])[:, 1]
        maxdiff[m] = float(np.abs(a - b).max())
    checks["refit_vs_frozen_joblib_max_abs_diff"] = maxdiff
    checks["development_median_frozen"] = med0
    checks["tss_cut_phase_b"] = cut
    if max(maxdiff.values()) > 1e-9 or abs(med0 - cut) > 1e-9:
        sys.exit(f"STOP: refit differs from the frozen models: {maxdiff}, median {med0} vs {cut}")
    # ---- check 3: held-out values with the frozen models
    prf = {m: joblib.load(SECOND / f"{m}.joblib").predict_proba(Zh0[cols])[:, 1] for m, cols in FEATS.items()}
    goth = summary(yy, prf)
    checks["heldout_reproduced"] = goth == EXPECT_HEL
    checks["heldout_got"] = goth
    if not checks["heldout_reproduced"]:
        sys.exit(f"STOP: held-out values not reproduced: {goth}")
    # ---- scenarios
    rows = []
    for sc, dmask, hmask in (("frozen", None, None),
                             ("A_8_missing", serial_dev | neg_dev, neg_hel),
                             ("B_6_missing", serial_dev, pd.Series(False, index=Wh.index))):
        tss = X.since_surgery_days if dmask is None else X.since_surgery_days.mask(dmask)
        th = Wh.tss_raw if hmask is None else Wh.tss_raw.mask(hmask)
        rd = summary(y, crossfit(X, tss))
        med = float(tss.median())
        Z = X.assign(tss=tss.fillna(med))
        Zh = Wh.assign(tss=th.fillna(med))
        pr = {m: pipe().fit(Z[cols], y).predict_proba(Zh[cols])[:, 1] for m, cols in FEATS.items()}
        rh = summary(yy, pr)
        # alternative held-out imputation with the frozen constant 729.56 (only differs if a held-out value is missing)
        Zh2 = Wh.assign(tss=th.fillna(cut))
        pr2 = {m: pipe().fit(Z[cols], y).predict_proba(Zh2[cols])[:, 1] for m, cols in FEATS.items()}
        rh2 = summary(yy, pr2)
        for coh, r, n, nm, nmiss, imp in (
                ("development (cross-fitted)", rd, len(y), int(y.sum()), int(tss.isna().sum()), "training-fold median"),
                ("held-out", rh, len(yy), int(yy.sum()), int(th.isna().sum()), f"development median {med:.2f} d"),
                ("held-out, imputation 729.56 d", rh2, len(yy), int(yy.sum()), int(th.isna().sum()),
                 f"frozen constant {cut:.2f} d")):
            if coh.startswith("held-out, imputation") and not int(th.isna().sum()):
                continue
            rows.append(dict(scenario=sc, cohort=coh, patients=n, idh_mutant=nm, tss_missing=nmiss, imputation=imp,
                             auroc_E_model1=r["E_model1"], auroc_E_model2_imaging_only=r["E_model2_primary"],
                             difference_model2_minus_model1=r["diff"], delong_p=r["delong"]))
    R = pd.DataFrame(rows)
    R.to_csv(out / "e_model1_sensitivity.csv", index=False)
    src = {str(f): sha(f) for f in [DET, G0 / "strata_dev.parquet", G0 / "age_dev.parquet", LAB, SPLIT, PRED,
                                     G0 / "LOCKED_heldout_strata.parquet", G0 / "LOCKED_heldout_age.parquet",
                                     SECOND / "SHA256SUMS", SECOND / "E_model1.joblib", SECOND / "E_model2_primary.joblib",
                                     PHASEB] + CODE}
    (out / "e_model1_sensitivity_checks.json").write_text(json.dumps(dict(checks=checks, sources=src), indent=1))
    print(json.dumps(checks, indent=1))
    print(R.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
