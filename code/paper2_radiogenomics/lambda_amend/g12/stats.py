"""Statistics of the gate reports: AUROC, patient-level bootstrap stratified by IDH (2000 resamples, as Gate 0),
DeLong test for paired AUROCs, ICC(2,1) (two-way random effects, absolute agreement, single measurement) of the
predicted probabilities between the two visits, Cohen's kappa at a threshold, mean absolute difference."""
import numpy as np
from scipy import stats as st
from sklearn.metrics import roc_auc_score


def auc(y, p):
    y = np.asarray(y)
    return float(roc_auc_score(y, p)) if len(set(y.tolist())) == 2 else float("nan")


def boot_idx(y, B, seed):
    """B index arrays, resampling patients within each IDH class (class sizes kept)"""
    y = np.asarray(y)
    rng = np.random.default_rng(seed)
    g = [np.where(y == c)[0] for c in np.unique(y)]
    return [np.concatenate([rng.choice(ix, len(ix), replace=True) for ix in g]) for _ in range(B)]


def ci(vals, est):
    v = np.asarray([x for x in vals if np.isfinite(x)])
    if not len(v):
        return est, float("nan"), float("nan")
    return est, float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))


def auc_ci(y, p, idx):
    y, p = np.asarray(y), np.asarray(p)
    return ci([auc(y[i], p[i]) for i in idx], auc(y, p))


def auc_diff_ci(y, pa, pb, idx):
    """AUROC(a) - AUROC(b), same patients, paired bootstrap"""
    y, pa, pb = map(np.asarray, (y, pa, pb))
    return ci([auc(y[i], pa[i]) - auc(y[i], pb[i]) for i in idx], auc(y, pa) - auc(y, pb))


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


def delong(y, pa, pb):
    """two-sided p of the DeLong test for two correlated AUROCs (Sun and Xu 2014 fast algorithm)"""
    y = np.asarray(y).astype(int)
    pos, neg = np.where(y == 1)[0], np.where(y == 0)[0]
    m, n = len(pos), len(neg)
    if m < 2 or n < 2:
        return float("nan")
    preds = np.vstack([np.asarray(pa, float), np.asarray(pb, float)])
    order = np.concatenate([pos, neg])
    P = preds[:, order]
    tx = np.array([_midrank(r[:m]) for r in P])
    ty = np.array([_midrank(r[m:]) for r in P])
    tz = np.array([_midrank(r) for r in P])
    aucs = tz[:, :m].sum(1) / m / n - (m + 1.0) / 2.0 / n
    v01 = (tz[:, :m] - tx) / n
    v10 = 1.0 - (tz[:, m:] - ty) / m
    s = np.cov(v01) / m + np.cov(v10) / n
    var = s[0, 0] + s[1, 1] - 2 * s[0, 1]
    if var <= 0:
        return float("nan")
    z = (aucs[0] - aucs[1]) / np.sqrt(var)
    return float(2 * st.norm.sf(abs(z)))


def icc21(x1, x2):
    X = np.column_stack([np.asarray(x1, float), np.asarray(x2, float)])
    n, k = X.shape
    if n < 3:
        return float("nan")
    g = X.mean()
    ssr = k * ((X.mean(1) - g) ** 2).sum()
    ssc = n * ((X.mean(0) - g) ** 2).sum()
    sse = ((X - g) ** 2).sum() - ssr - ssc
    msr, msc, mse = ssr / (n - 1), ssc / (k - 1), sse / ((n - 1) * (k - 1))
    den = msr + (k - 1) * mse + k * (msc - mse) / n
    return float((msr - mse) / den) if den > 0 else float("nan")


def kappa(a, b):
    a, b = np.asarray(a).astype(int), np.asarray(b).astype(int)
    po = float((a == b).mean())
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def youden(y, p):
    from sklearn.metrics import roc_curve
    y = np.asarray(y)
    if len(set(y.tolist())) < 2:
        return 0.5
    f, t, th = roc_curve(y, p)
    j = int(np.argmax(t - f))
    return float(min(th[j], 1.0))
