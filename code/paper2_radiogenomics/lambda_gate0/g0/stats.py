"""AUROC, patient-level bootstrap (2000 resamples), paired difference, DeLong test for paired AUROCs."""
import numpy as np
from scipy import stats as st


def auc(y, p):
    y, p = np.asarray(y), np.asarray(p, float)
    n1, n0 = (y == 1).sum(), (y == 0).sum()
    if n1 == 0 or n0 == 0:
        return np.nan
    r = st.rankdata(p)
    return (r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def boot_idx(n, B, seed, y=None):
    """B resamples of n rows (patients); resamples without both classes are redrawn"""
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < B:
        i = rng.integers(0, n, n)
        if y is None or (0 < y[i].sum() < n):
            out.append(i)
    return out


def ci(v):
    v = np.asarray(v, float)
    v = v[~np.isnan(v)]
    return (np.quantile(v, 0.025), np.quantile(v, 0.975)) if len(v) else (np.nan, np.nan)


def boot_auc(y, p, idx):
    return ci([auc(y[i], p[i]) for i in idx])


def boot_diff(y, p1, p2, idx):
    return ci([auc(y[i], p1[i]) - auc(y[i], p2[i]) for i in idx])


def _midrank(x):
    j = np.argsort(x)
    z = x[j]
    n = len(x)
    t = np.zeros(n)
    i = 0
    while i < n:
        k = i
        while k < n and z[k] == z[i]:
            k += 1
        t[i:k] = 0.5 * (i + k - 1) + 1
        i = k
    out = np.empty(n)
    out[j] = t
    return out


def delong(y, p1, p2):
    """paired DeLong test (Sun & Xu 2014): returns (auc1, auc2, p-value two-sided)"""
    y = np.asarray(y)
    pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
    m, n = len(pos), len(neg)
    preds = np.vstack([p1, p2]).astype(float)
    k = 2
    tx, ty, tz = np.empty((k, m)), np.empty((k, n)), np.empty((k, m + n))
    for r in range(k):
        tx[r] = _midrank(preds[r, pos])
        ty[r] = _midrank(preds[r, neg])
        tz[r] = _midrank(np.concatenate([preds[r, pos], preds[r, neg]]))
    aucs = tz[:, :m].sum(1) / m / n - (m + 1.0) / 2.0 / n
    v01 = (tz[:, :m] - tx) / n
    v10 = 1.0 - (tz[:, m:] - ty) / m
    s = np.cov(v01) / m + np.cov(v10) / n
    var = s[0, 0] + s[1, 1] - 2 * s[0, 1]
    if var <= 0:
        return aucs[0], aucs[1], 1.0
    z = (aucs[0] - aucs[1]) / np.sqrt(var)
    return aucs[0], aucs[1], float(2 * st.norm.sf(abs(z)))


def icc21(x1, x2):
    """ICC(2,1) (two-way random, absolute agreement, single measure; Shrout & Fleiss) per column.
    x1, x2: (subjects, features) for visit 1 and visit 2; rows with a missing value are left out per feature."""
    out = np.full(x1.shape[1], np.nan)
    for j in range(x1.shape[1]):
        a, b = x1[:, j], x2[:, j]
        ok = ~(np.isnan(a) | np.isnan(b))
        n = ok.sum()
        if n < 10:
            continue
        Y = np.c_[a[ok], b[ok]]
        k = 2
        gm = Y.mean()
        msr = k * ((Y.mean(1) - gm) ** 2).sum() / (n - 1)
        msc = n * ((Y.mean(0) - gm) ** 2).sum() / (k - 1)
        sse = ((Y - Y.mean(1, keepdims=True) - Y.mean(0, keepdims=True) + gm) ** 2).sum()
        mse = sse / ((n - 1) * (k - 1))
        den = msr + (k - 1) * mse + k * (msc - mse) / n
        out[j] = (msr - mse) / den if den > 0 else np.nan
    return out
