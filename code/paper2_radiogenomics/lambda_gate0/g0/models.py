"""Learners of Gate 0 (protocol v6, Section 8 "Model selection"), fitted on the training folds only.

Preprocessing (as the project's radiogenomics/classical.py): median imputation with missing-value indicators,
near-constant features removed, |r| > 0.95 features removed, standard scaling; univariate selection (SelectKBest,
F-test) before random forest, XGBoost and TabPFN. Everything is fitted on the training rows only.

  logreg          age only / volumetric (C tuned)
  l1_logreg, random_forest, xgboost, tabpfn      one classifier each (descriptive)
  nested          ONE pipeline that chooses the classifier (L1 logistic regression, random forest, XGBoost or TabPFN),
                  the number of selected features and the hyperparameters by inner stratified cross-validation within
                  the training folds (highest mean inner AUROC), then refits the chosen pipeline on all training rows.
                  The classifier is never picked afterwards from out-of-fold results.
TabPFN runs on the CPU everywhere (configs/gate0.yaml: tabpfn_device), so that the shuffled-label run on Lambda and
the true-label run on the Mac execute the same code path. G0_QUICK=1 (local test only) shrinks every grid to 1-2
values."""
import os

import numpy as np
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import SelectKBest, VarianceThreshold, f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV, StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

QUICK = os.environ.get("G0_QUICK") == "1"
NESTED_CHOICES = ("l1_logreg", "random_forest", "xgboost", "tabpfn")


class DropCorrelated(BaseEstimator, TransformerMixin):
    def __init__(self, threshold=0.95):
        self.threshold = threshold

    def fit(self, X, y=None):
        if X.shape[1] < 2:
            self.keep_ = np.ones(X.shape[1], bool)
            return self
        with np.errstate(invalid="ignore", divide="ignore"):
            c = np.nan_to_num(np.abs(np.corrcoef(X, rowvar=False)))
        keep = np.ones(X.shape[1], bool)
        for i in range(X.shape[1]):
            if keep[i]:
                keep[(c[i] > self.threshold) & (np.arange(X.shape[1]) > i)] = False
        self.keep_ = keep
        return self

    def transform(self, X):
        return X[:, self.keep_]


def _pre():
    return [("impute", SimpleImputer(strategy="median", add_indicator=True)), ("var", VarianceThreshold(1e-8)),
            ("corr", DropCorrelated(0.95)), ("scale", StandardScaler())]


def _clf(name, seed, device="cpu"):
    if name == "logreg":
        return LogisticRegression(max_iter=5000, class_weight="balanced")
    if name == "l1_logreg":
        return LogisticRegression(penalty="l1", solver="saga", max_iter=20000, class_weight="balanced", random_state=seed)
    if name == "random_forest":
        return RandomForestClassifier(n_estimators=500, class_weight="balanced_subsample", n_jobs=1, random_state=seed)
    if name == "xgboost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=300, objective="binary:logistic", eval_metric="logloss", tree_method="hist",
                             random_state=seed, n_jobs=1)
    if name == "tabpfn":
        from tabpfn import TabPFNClassifier
        return TabPFNClassifier(device=device, random_state=seed)
    raise ValueError(name)


def _grid(name, n_features, max_tabpfn, prefix="clf__"):
    k = [k for k in (10, 20, 50, 100) if k < n_features] or [n_features]
    g = {"logreg": {"C": [0.01, 0.1, 1, 10]},
         "l1_logreg": {"C": [0.01, 0.05, 0.1, 0.5, 1]},
         "random_forest": {"max_depth": [3, 6, None], "min_samples_leaf": [1, 5]},
         "xgboost": {"max_depth": [2, 3, 4], "learning_rate": [0.03, 0.1], "subsample": [0.8]},
         "tabpfn": {}}[name]
    if QUICK:
        g = {a: v[:1] for a, v in g.items()}
        k = k[:1]
    out = {prefix + a: v for a, v in g.items()}
    if name in ("random_forest", "xgboost"):
        out["sel__k"] = k
    if name == "tabpfn":
        out["sel__k"] = [x for x in k if x <= max_tabpfn] or [min(max_tabpfn, n_features)]
    return out


def learner(name, n_features, seed, max_tabpfn=100, device="cpu"):
    """(pipeline, parameter grid) for GridSearchCV"""
    if name == "nested":
        grids = []
        for c in NESTED_CHOICES:
            if c == "tabpfn" and not tabpfn_available():
                continue
            g = {"clf": [_clf(c, seed, device)], **_grid(c, n_features, max_tabpfn)}
            g["sel"] = [SelectKBest(f_classif)] if c != "l1_logreg" else ["passthrough"]
            grids.append(g)
        return Pipeline(_pre() + [("sel", "passthrough"), ("clf", _clf("l1_logreg", seed))]), grids
    steps = _pre()
    if name in ("random_forest", "xgboost", "tabpfn"):
        steps.append(("sel", SelectKBest(f_classif)))
    return Pipeline(steps + [("clf", _clf(name, seed, device))]), _grid(name, n_features, max_tabpfn)


_TABPFN = None


def tabpfn_available():
    global _TABPFN
    if _TABPFN is None:
        _TABPFN = os.environ.get("G0_NO_TABPFN") != "1"
        if _TABPFN:
            try:
                import tabpfn  # noqa: F401
            except Exception:  # noqa: BLE001
                _TABPFN = False
    return _TABPFN


def chosen_name(est):
    c = est.named_steps["clf"]
    n = type(c).__name__
    if n == "LogisticRegression":
        return "l1_logreg" if c.penalty == "l1" else "logreg"
    return {"RandomForestClassifier": "random_forest", "XGBClassifier": "xgboost",
            "TabPFNClassifier": "tabpfn"}.get(n, n)


def _search(name, Xtr, ytr, seed, inner_folds, max_tabpfn, device):
    pipe, grid = learner(name, Xtr.shape[1], seed, max_tabpfn, device)
    cv = StratifiedKFold(inner_folds, shuffle=True, random_state=seed)
    gs = GridSearchCV(pipe, grid, scoring="roc_auc", cv=cv, n_jobs=1, refit=True, error_score=np.nan)
    gs.fit(Xtr, ytr)
    return gs


def _hash_value(h, v):
    if isinstance(v, np.ndarray):
        if v.dtype == object:
            for x in v.ravel():
                _hash_value(h, x)
        else:
            h.update(str(v.dtype).encode() + str(v.shape).encode() + np.ascontiguousarray(v).tobytes())
    elif isinstance(v, (int, float, str, bool, np.generic)) or v is None:
        h.update(repr(v).encode())
    elif isinstance(v, (list, tuple)):
        for x in v:
            _hash_value(h, x)
    elif hasattr(v, "tree_"):                                  # a fitted decision tree
        for a in ("threshold", "feature", "value"):
            _hash_value(h, getattr(v.tree_, a))


def fingerprint(est):
    """SHA-256 of everything a fitted pipeline learned from its training rows: imputation statistics, removed and
    selected features, scaling, coefficients, trees, boosted model, TabPFN's stored training data, chosen parameters.
    If any row of the outer evaluation fold had reached the fit, the fingerprint would change (self-test)."""
    import hashlib
    h = hashlib.sha256()
    for name, step in est.steps:
        h.update(name.encode())
        if step == "passthrough" or step is None:
            continue
        for a in sorted(vars(step)):
            if a.endswith("_") and not a.startswith("_"):
                h.update(a.encode())
                _hash_value(h, getattr(step, a))
        if hasattr(step, "get_booster"):
            h.update(bytes(step.get_booster().save_raw("ubj")))
    return h.hexdigest()


def fit_predict(name, Xtr, ytr, Xte, seed, inner_folds=3, max_tabpfn=100, device="cpu"):
    """fit on the training rows only (selection by inner stratified CV), predict P(positive class) of Xte.
    Returns (probabilities, info). Xte is never seen by the fit."""
    gs = _search(name, Xtr, ytr, seed, inner_folds, max_tabpfn, device)
    est = gs.best_estimator_
    p = gs.predict_proba(Xte)[:, list(est.classes_).index(1)]
    bp = {k: (chosen_name(est) if k == "clf" else ("SelectKBest" if k == "sel" and v != "passthrough" else v))
          for k, v in gs.best_params_.items()}
    info = dict(best_params=bp, best_inner_auc=float(gs.best_score_), classifier=chosen_name(est),
                fingerprint=fingerprint(est))
    if name == "nested":                       # best inner AUROC of each candidate classifier (transparency)
        r = gs.cv_results_
        names = [chosen_name(Pipeline([("clf", c)])) if not isinstance(c, str) else c for c in r["param_clf"]]
        for c in set(names):
            sc = [s for s, n in zip(r["mean_test_score"], names) if n == c]
            info[f"inner_auc_{c}"] = float(np.nanmax(sc)) if sc else float("nan")
    return p, info


def selection_signature(name, Xtr, ytr, seed, inner_folds=3, max_tabpfn=100, device="cpu"):
    """what was selected / fitted on the training rows (leakage check): chosen classifier and hyperparameters, kept
    columns, univariate selection and coefficients / feature importances"""
    gs = _search(name, Xtr, ytr, seed, inner_folds, max_tabpfn, device)
    est = gs.best_estimator_
    sig = [chosen_name(est), str({k: v for k, v in gs.best_params_.items() if k not in ("clf", "sel")}),
           est.named_steps["corr"].keep_.tobytes()]
    sel = est.named_steps.get("sel")
    if sel is not None and sel != "passthrough":
        sig.append(sel.get_support().tobytes())
    clf = est.named_steps["clf"]
    if hasattr(clf, "coef_"):
        sig.append(np.round(clf.coef_, 8).tobytes())
    elif hasattr(clf, "feature_importances_"):
        sig.append(np.round(clf.feature_importances_, 8).tobytes())
    return sig


os.environ.setdefault("OMP_NUM_THREADS", "1")
