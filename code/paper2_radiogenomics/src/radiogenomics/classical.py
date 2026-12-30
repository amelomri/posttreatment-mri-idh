"""Classical baselines (Experiments): age only (logistic regression on age at the scan), B1 (volumetric features +
logistic regression), B2 (PyRadiomics + L1 logistic regression, Random Forest, XGBoost, TabPFN), each also with age
added as a feature (--clinical age). Task: --task idh (binary IDH-mutant vs wildtype, the PRIMARY endpoint; partially
labelled IDH-mutant scans are used) or --task subtype (3-class WHO 2021 subtype, secondary). Treatment variables are
never features (clinical.py: they follow the genotype and would leak the label).

Everything that learns from data is fitted inside the training patients only: missing-value handling, removal of
near-constant and highly correlated features, scaling, univariate selection and the hyperparameters (inner 3-fold
patient-grouped CV; AUC for idh, macro-AUC for subtype). Subtype task: partially labelled scans (IDH-mutant without
1p/19q) are left out of training.
For each training fold k the fitted model predicts the validation fold (for model comparison on the folds);
--heldout refits on all training folds with the hyperparameters chosen by inner CV and predicts the test sets of the
setting (locked until step 9). Output: work/predictions/<setting>/<tag>/cv_predictions[_<test mask>].csv (CV,
with cohort, time point and fold) and seed0_<mask>.csv (held-out; same format as the deep models), where
<tag> = B_<features>[+age]_<model>__<task>, e.g. B_age_logreg__idh, B_pyradiomics_expert+age_l1_logreg__idh.
Columns p0, p1, p2 as for the deep models; for --task idh: p0 = 1 - p(IDH-mutant), p1 = p(IDH-mutant), p2 = 0, so
that metrics.idh_auc (p1 + p2) applies to every model (macro-AUC is not defined for idh-task models).
--model cohort_only: class frequencies of the scan's cohort only (the floor of the cohort shortcut in E5).

Run:  python -m radiogenomics.classical --setting E2 --features pyradiomics_expert --clinical age --model l1_logreg \
          --task idh [--heldout]
      python -m radiogenomics.classical --setting E2 --features none --clinical age --model logreg --task idh   (age only)
"""
import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import SelectKBest, VarianceThreshold, f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .clinical import check_inputs
from .data import patient_labels
from .io_utils import load_yaml, paths, read_json, require_heldout_unlocked
from .splits import scans_for


class DropCorrelated(BaseEstimator, TransformerMixin):
    def __init__(self, threshold=0.95):
        self.threshold = threshold

    def fit(self, X, y=None):
        if X.shape[1] < 2:                       # e.g. age only
            self.keep_ = np.ones(X.shape[1], bool)
            return self
        c = np.abs(np.corrcoef(X, rowvar=False))
        c = np.nan_to_num(c)
        keep = np.ones(X.shape[1], bool)
        for i in range(X.shape[1]):
            if keep[i]:
                keep[(c[i] > self.threshold) & (np.arange(X.shape[1]) > i)] = False
        self.keep_ = keep
        return self

    def transform(self, X):
        return X[:, self.keep_]


THREADS = int(os.environ.get("CLASSICAL_THREADS", "-1"))   # scripts/07_classical.sh runs several models at once


def cohort_only(train, test, task):
    """floor of the cohort shortcut (E5): the class frequencies of the training scans of the test scan's cohort
    (+1 smoothing), i.e. what a model can get from cohort membership alone"""
    out = test[["scan_id", "patient_id", "target"]].copy()
    p = np.zeros((len(test), 3))
    for coh in test.cohort.unique():
        y = train.y[train.cohort == coh].to_numpy()
        k = 2 if task == "idh" else 3
        f = (np.bincount(y, minlength=k)[:k] + 1.0) / (len(y) + k)
        p[(test.cohort == coh).to_numpy(), :k] = f
    for c in range(3):
        out[f"p{c}"] = p[:, c]
    return out, {"cohort_frequencies": True}


def models(name, n_features, task):
    k = [k for k in (10, 20, 50, 100) if k < n_features] or [n_features]
    pre = [("impute", SimpleImputer(strategy="median", add_indicator=True)), ("var", VarianceThreshold(1e-8)),
           ("corr", DropCorrelated(0.95)), ("scale", StandardScaler())]
    if name == "logreg":       # B1
        return Pipeline(pre + [("clf", LogisticRegression(max_iter=5000, class_weight="balanced"))]), \
            {"clf__C": [0.01, 0.1, 1, 10]}
    if name == "l1_logreg":
        return Pipeline(pre + [("clf", LogisticRegression(penalty="l1", solver="saga", max_iter=20000,
                                                          class_weight="balanced"))]), {"clf__C": [0.01, 0.05, 0.1, 0.5, 1]}
    if name == "random_forest":
        return Pipeline(pre + [("sel", SelectKBest(f_classif)), ("clf", RandomForestClassifier(
            n_estimators=500, class_weight="balanced_subsample", n_jobs=THREADS, random_state=0))]), \
            {"sel__k": k, "clf__max_depth": [3, 6, None], "clf__min_samples_leaf": [1, 5]}
    if name == "xgboost":
        from xgboost import XGBClassifier
        return Pipeline(pre + [("sel", SelectKBest(f_classif)), ("clf", XGBClassifier(
            n_estimators=300, objective="binary:logistic" if task == "idh" else "multi:softprob",
            eval_metric="logloss" if task == "idh" else "mlogloss", tree_method="hist",
            random_state=0, n_jobs=max(THREADS, 1)))]), \
            {"sel__k": k, "clf__max_depth": [2, 3, 4], "clf__learning_rate": [0.03, 0.1], "clf__subsample": [0.8]}
    if name == "tabpfn":       # TabPFN has limits on the number of features: select first
        from tabpfn import TabPFNClassifier
        return Pipeline(pre + [("sel", SelectKBest(f_classif)), ("clf", TabPFNClassifier())]), \
            {"sel__k": [k_ for k_ in k if k_ <= 100] or [min(100, n_features)]}
    raise ValueError(name)


def with_y(t, task):
    """training target: idh -> 1 IDH-mutant (classes 1, 2 and partial -1), 0 wildtype; subtype -> class 0-2 (partial
    labels dropped)"""
    t = t[t.target >= (-1 if task == "idh" else 0)].copy()
    t["y"] = (t.target != 0).astype(int) if task == "idh" else t.target.astype(int)
    return t


def fit_predict(train, test, feats, name, seed, task):
    train = with_y(train, task)
    if name == "cohort_only":
        return cohort_only(train, test, task)
    X, y, g = train[feats].to_numpy(float), train.y.to_numpy(), train.patient_id.to_numpy()
    pipe, grid = models(name, len(feats), task)
    cv = StratifiedGroupKFold(3, shuffle=True, random_state=seed)
    gs = GridSearchCV(pipe, grid, scoring="roc_auc" if task == "idh" else "roc_auc_ovr", cv=cv, n_jobs=1,
                      refit=True, error_score=np.nan)
    gs.fit(X, y, groups=g)
    p = gs.predict_proba(test.reindex(columns=feats).to_numpy(float))  # missing features -> imputed
    out = test[["scan_id", "patient_id", "target"]].copy()
    if task == "idh":
        pm = p[:, list(gs.classes_).index(1)]
        out["p0"], out["p1"], out["p2"] = 1 - pm, pm, 0.0
    else:
        for c in range(3):
            out[f"p{c}"] = p[:, list(gs.classes_).index(c)] if c in gs.classes_ else 0.0
    return out, gs.best_params_


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setting", required=True, choices=["E1", "E2", "E3", "E4", "E5"])
    ap.add_argument("--features", required=True, help="file stem in work/features, e.g. volumetric_expert; 'none' "
                                                       "with --clinical age = the age-only model")
    ap.add_argument("--clinical", choices=["age"], action="append", default=[],
                    help="add age at the scan as a feature (the only clinical input allowed)")
    ap.add_argument("--task", choices=["idh", "subtype"], default="idh")
    ap.add_argument("--model", required=True,
                    choices=["logreg", "l1_logreg", "random_forest", "xgboost", "tabpfn", "cohort_only"])
    ap.add_argument("--heldout", action="store_true", help="refit on all training folds and predict the test sets "
                                                           "(locked until step 9)")
    ap.add_argument("--test-features", help="feature file for the validation / test scans (e.g. pyradiomics_OOF: "
                                            "trained on expert-mask features, applied to automatic-mask features)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    P = paths()
    S = load_yaml("experiments.yaml")["settings"][a.setting]
    if a.heldout:
        require_heldout_unlocked(f"classical {a.setting} {a.features} {a.model} {a.task}")
    labels = patient_labels(P["work"]["patients"])
    man = pd.read_csv(P["work"]["manifest"])
    age = man[["scan_id"]].assign(age=pd.to_numeric(man["age"], errors="coerce") if "age" in man else np.nan)
    man = man[["scan_id", "cohort", "timepoint"]]
    if a.features == "none":
        if not a.clinical and a.model != "cohort_only":
            raise SystemExit("--features none needs --clinical age (the age-only model)")
        F = man[["scan_id"]]
    else:
        F = pd.read_csv(Path(P["work"]["features"]) / f"{a.features}.csv")
    FT = pd.read_csv(Path(P["work"]["features"]) / f"{a.test_features}.csv") if a.test_features else F
    if "age" in a.clinical:
        F, FT = F.merge(age, on="scan_id", how="left"), FT.merge(age, on="scan_id", how="left")
    feats = [c for c in F.columns if c != "scan_id"]
    check_inputs(feats)

    def table(rows, feat_table):
        rows = rows[[c for c in rows.columns if c == "scan_id" or c not in feat_table.columns]]   # e.g. age
        t = rows.merge(feat_table, on="scan_id", how="inner")   # rows (manifest) carry cohort and timepoint
        t["target"] = [labels.get(p, (-2,))[0] for p in t.patient_id]
        return t

    n_folds = len(read_json(P["work"]["splits"])["folds"])
    if a.model == "cohort_only":
        tag = f"B_cohort_only__{a.task}"
    else:
        stem = "age" if a.features == "none" else a.features + ("+age" if "age" in a.clinical else "")
        tag = f"B_{stem}_{a.model}__{a.task}"
    out_dir = Path(P["work"]["predictions"]) / a.setting / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    if not a.heldout:
        # the validation fold of every cohort the model is trained or validated on (E5: also the PDGM scans), so that
        # AUCs within each cohort, the pooled AUC and the paired pre/post analysis come from the same predictions
        val_cohorts = list(dict.fromkeys(S["val"] + S["train"]))
        res = []
        for k in range(n_folds):
            tr = table(scans_for([f"fold{j}" for j in range(n_folds) if j != k], S["train"]), F)
            va = table(scans_for([f"fold{k}"], val_cohorts), FT)
            pred, best = fit_predict(tr, va, feats, a.model, a.seed, a.task)
            pred = pred.merge(va[["scan_id", "cohort", "timepoint"]], on="scan_id", how="left")
            pred["fold"] = k
            res.append(pred)
            print(f"fold {k}: {best}")
        fn = out_dir / ("cv_predictions.csv" if not a.test_features else
                        f"cv_predictions_{a.test_features.split('_')[-1]}.csv")
        pd.concat(res).to_csv(fn, index=False)
        print("wrote", fn)
        return
    tr = table(scans_for([f"fold{j}" for j in range(n_folds)], S["train"]), F)
    parts = [scans_for([t["split"]], [t["cohort"]], t.get("paired_only", False)) for t in S["test"]]
    te = table(pd.concat(parts, ignore_index=True).drop_duplicates("scan_id"), FT)
    pred, best = fit_predict(tr, te[te.patient_id.isin(labels)], feats, a.model, a.seed, a.task)
    pred = pred.merge(man, on="scan_id", how="left")
    mask = (a.test_features or a.features).split("_")[-1] if a.features != "none" else "expert"
    fn = out_dir / f"seed{a.seed}_{mask}.csv"
    pred.to_csv(fn, index=False)
    print("best parameters:", best, "| wrote", fn)


if __name__ == "__main__":
    main()
