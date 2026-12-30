"""Statistics: patient-level (cluster) bootstrap CIs and paired differences, DeLong test for paired AUCs,
McNemar test, Cohen's kappa and Holm correction. Scans of one patient are resampled together."""
import numpy as np
import pandas as pd
from scipy import stats as st
from sklearn.metrics import cohen_kappa_score


def cluster_bootstrap(df, fn, n=2000, seed=0, ci=0.95):
    """estimate and percentile CI of fn(df), resampling patients (column patient_id) with replacement"""
    rng = np.random.default_rng(seed)
    groups = {p: g for p, g in df.groupby("patient_id")}
    keys = list(groups)
    est = fn(df)
    vals = []
    for _ in range(n):
        pick = rng.choice(len(keys), len(keys), replace=True)
        v = fn(pd.concat([groups[keys[i]] for i in pick], ignore_index=True))
        if np.isfinite(v):
            vals.append(v)
    if not vals:  # metric undefined in every resample (e.g. a class absent from this test group)
        return est, np.nan, np.nan
    a = (1 - ci) / 2
    return est, float(np.quantile(vals, a)), float(np.quantile(vals, 1 - a))


def paired_bootstrap_diff(a, b, fn, n=2000, seed=0, ci=0.95):
    """difference fn(b) - fn(a) of two models on the same scans (merged on scan_id), patient-level bootstrap;
    two-sided p from the bootstrap distribution"""
    m = a.merge(b, on=["scan_id", "patient_id", "target"], suffixes=("_a", "_b"))
    A = m[["scan_id", "patient_id", "target"] + [f"p{i}_a" for i in range(3)]].rename(
        columns={f"p{i}_a": f"p{i}" for i in range(3)})
    B = m[["scan_id", "patient_id", "target"] + [f"p{i}_b" for i in range(3)]].rename(
        columns={f"p{i}_b": f"p{i}" for i in range(3)})
    rng = np.random.default_rng(seed)
    pa = {p: g for p, g in A.groupby("patient_id")}
    pb = {p: g for p, g in B.groupby("patient_id")}
    keys = list(pa)
    est = fn(B) - fn(A)
    d = []
    for _ in range(n):
        pick = rng.choice(len(keys), len(keys), replace=True)
        x = fn(pd.concat([pb[keys[i]] for i in pick])) - fn(pd.concat([pa[keys[i]] for i in pick]))
        if np.isfinite(x):
            d.append(x)
    d = np.asarray(d)
    if not len(d):  # metric undefined in every resample
        return est, np.nan, np.nan, np.nan
    a_ = (1 - ci) / 2
    p = min(1.0, 2 * min((d <= 0).mean(), (d >= 0).mean()))
    return est, float(np.quantile(d, a_)), float(np.quantile(d, 1 - a_)), float(p)


def _midrank(x):
    order = np.argsort(x)
    xs = x[order]
    n = len(x)
    t = np.zeros(n)
    i = 0
    while i < n:
        j = i
        while j < n and xs[j] == xs[i]:
            j += 1
        t[i:j] = 0.5 * (i + j - 1) + 1
        i = j
    out = np.empty(n)
    out[order] = t
    return out


def delong(y, s1, s2):
    """DeLong test for two correlated AUCs (binary y); returns auc1, auc2, p"""
    y = np.asarray(y).astype(bool)
    pos, neg = np.where(y)[0], np.where(~y)[0]
    m, n = len(pos), len(neg)
    aucs, v10, v01 = [], [], []
    for s in (np.asarray(s1, float), np.asarray(s2, float)):
        tx, ty, tz = _midrank(s[pos]), _midrank(s[neg]), _midrank(np.concatenate([s[pos], s[neg]]))
        aucs.append((tz[:m].sum() - m * (m + 1) / 2) / (m * n))
        v10.append((tz[:m] - tx) / n)
        v01.append(1 - (tz[m:] - ty) / m)
    s10, s01 = np.cov(np.vstack(v10)), np.cov(np.vstack(v01))
    var = (s10[0, 0] + s10[1, 1] - 2 * s10[0, 1]) / m + (s01[0, 0] + s01[1, 1] - 2 * s01[0, 1]) / n
    z = (aucs[0] - aucs[1]) / np.sqrt(var) if var > 0 else 0.0
    return float(aucs[0]), float(aucs[1]), float(2 * st.norm.sf(abs(z)))


def mcnemar(correct_a, correct_b):
    """exact McNemar test on paired correct/incorrect decisions"""
    a, b = np.asarray(correct_a, bool), np.asarray(correct_b, bool)
    n01, n10 = int((a & ~b).sum()), int((~a & b).sum())
    return n01, n10, float(st.binomtest(n01, n01 + n10, 0.5).pvalue) if n01 + n10 else 1.0


def kappa(pred_a, pred_b):
    return float(cohen_kappa_score(pred_a, pred_b))


def holm(pvals):
    """Holm-adjusted p-values; undefined (NaN) p-values stay NaN and do not count as tests"""
    p = np.asarray(pvals, float)
    ok = np.where(np.isfinite(p))[0]
    order = ok[np.argsort(p[ok])]
    adj = np.full_like(p, np.nan)
    running = 0.0
    for r, i in enumerate(order):
        running = max(running, (len(ok) - r) * p[i])
        adj[i] = min(1.0, running)
    return adj
