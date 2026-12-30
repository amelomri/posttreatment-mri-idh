"""Metrics (Experiments, Metrics and statistics). Inputs are per-scan probability tables with columns p0, p1, p2
(IDH-wildtype, IDH-mutant 1p/19q-intact, IDH-mutant 1p/19q-codeleted) and target (-1 = IDH-mutant without 1p/19q)."""
import numpy as np
from sklearn.metrics import balanced_accuracy_score, roc_auc_score

P = ["p0", "p1", "p2"]


def macro_auc(df):
    """one-vs-rest macro-AUC of the 3-class subtype, fully labelled scans only"""
    d = df[df.target >= 0]
    if d.target.nunique() < 3:
        return np.nan
    return roc_auc_score(d.target, d[P].to_numpy(), multi_class="ovr", average="macro", labels=[0, 1, 2])


def idh_auc(df):
    """IDH-mutant vs wildtype; p(mutant) = p1 + p2; partially labelled scans count as mutant"""
    d = df[df.target >= -1]
    y = (d.target != 0).astype(int)
    return roc_auc_score(y, d.p1 + d.p2) if y.nunique() == 2 else np.nan


def codel_auc(df):
    """1p/19q codeleted vs intact within IDH-mutant scans; p = p2 / (p1 + p2)"""
    d = df[df.target.isin([1, 2])]
    y = (d.target == 2).astype(int)
    return roc_auc_score(y, d.p2 / (d.p1 + d.p2 + 1e-12)) if y.nunique() == 2 else np.nan


def balanced_acc(df):
    d = df[df.target >= 0]
    return balanced_accuracy_score(d.target, d[P].to_numpy().argmax(1))


def sens_spec(y, score, thr):
    pred = score >= thr
    y = np.asarray(y).astype(bool)
    return (pred & y).sum() / max(y.sum(), 1), (~pred & ~y).sum() / max((~y).sum(), 1)


def youden_threshold(y, score):
    """threshold maximising sensitivity + specificity (chosen on validation folds, applied to the test set)"""
    from sklearn.metrics import roc_curve
    fpr, tpr, thr = roc_curve(y, score)
    return float(thr[np.argmax(tpr - fpr)])


def brier(df):
    d = df[df.target >= 0]
    oh = np.eye(3)[d.target.to_numpy()]
    return float(((d[P].to_numpy() - oh) ** 2).sum(1).mean())


def ece(df, bins=10):
    """expected calibration error of the top-class probability"""
    d = df[df.target >= 0]
    p = d[P].to_numpy()
    conf, pred = p.max(1), p.argmax(1)
    acc = pred == d.target.to_numpy()
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            e += m.mean() * abs(acc[m].mean() - conf[m].mean())
    return float(e)


ALL = {"macro_auc": macro_auc, "idh_auc": idh_auc, "codel_auc": codel_auc, "balanced_acc": balanced_acc,
       "brier": brier, "ece": ece}


def summary(df):
    return {k: f(df) for k, f in ALL.items()}
