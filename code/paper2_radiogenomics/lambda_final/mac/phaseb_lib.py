"""Phase B (Mac) analysis functions, shared by the final run (phase_b.py) and the rehearsal on development data
(rehearsal_b.py), so that the rehearsal tests the code that produces REPORT_FINAL.md. Statistics: g12.stats of the
frozen amendment kit (AUROC, patient bootstrap stratified by IDH, 2,000 resamples, seed 2026, DeLong, ICC(2,1),
kappa). A threshold argument is either one number (final: frozen threshold) or {fold: threshold} (development:
per-fold thresholds, as amend_analyses.py)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
for p in (H / "paper2_radiogenomics/lambda_amend", H / "paper2_radiogenomics/lambda_gate0",
          H / "paper2_radiogenomics/src"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
from g12 import stats as S  # noqa: E402

B, SEED = 2000, 2026
RAD, VOL, AGE = "radiomics+age__nested", "volumetric+age__logreg", "age_only"
DEEP = ["armA", "armC", "robust", "imaging_only"]
MT = "multitask"
BINS = [(11, 50), (51, 200), (201, 10 ** 9)]
LABEL = {"armA": "arm A", "armC": "arm C", "robust": "robust", "imaging_only": "imaging-only", MT: "multi-task",
         RAD: "radiomics + age (nested)", VOL: "volumes + age", AGE: "age only"}


def f3(x, d=3):
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def fci(t, d=3):
    return f"{f3(t[0], d)} ({f3(t[1], d)} to {f3(t[2], d)})"


def thr_of(thr, fold):
    if isinstance(thr, dict):
        return np.asarray([thr[int(k)] for k in fold], float)
    return np.full(len(fold), float(thr))


def classify(p, thr, fold=None):
    return (np.asarray(p, float) >= thr_of(thr, fold if fold is not None else np.zeros(len(p)))).astype(int)


# ------------------------------------------------------------------------------------------------ discrimination
def sens_spec(y, c):
    y, c = np.asarray(y), np.asarray(c)
    se = ((c == 1) & (y == 1)).sum() / max((y == 1).sum(), 1)
    sp = ((c == 0) & (y == 0)).sum() / max((y == 0).sum(), 1)
    return float(se), float(sp)


def model_row(name, y, p, c, idx):
    """AUROC (95% CI), sensitivity and specificity at the threshold (95% CI), class counts"""
    y, p, c = np.asarray(y), np.asarray(p, float), np.asarray(c)
    se, sp = sens_spec(y, c)
    bse = [sens_spec(y[i], c[i]) for i in idx]
    return dict(model=name, n=len(y), n_mut=int(y.sum()), n_wt=int((y == 0).sum()), auc=S.auc_ci(y, p, idx),
                sens=S.ci([b[0] for b in bse], se), spec=S.ci([b[1] for b in bse], sp),
                tp=int(((c == 1) & (y == 1)).sum()), fn=int(((c == 0) & (y == 1)).sum()),
                tn=int(((c == 0) & (y == 0)).sum()), fp=int(((c == 1) & (y == 0)).sum()))


def md_models(rows):
    out = ["| model | patients (IDH-mut / wt) | AUROC (95% CI) | sensitivity (95% CI) | specificity (95% CI) | "
           "TP / FN / TN / FP |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {LABEL.get(r['model'], r['model'])} | {r['n']} ({r['n_mut']} / {r['n_wt']}) | {fci(r['auc'])} | "
                   f"{fci(r['sens'])} | {fci(r['spec'])} | {r['tp']} / {r['fn']} / {r['tn']} / {r['fp']} |")
    return out


def paired_row(name, ref, y, p, q, idx):
    """AUROC(p) - AUROC(q): paired bootstrap 95% CI and DeLong p"""
    return dict(model=name, ref=ref, diff=S.auc_diff_ci(y, p, q, idx), delong=S.delong(y, p, q))


def md_paired(rows, holm=None):
    out = ["| comparison | AUROC difference (95% CI; paired bootstrap) | DeLong p |" + (" Holm p |" if holm else ""),
           "|---|---|---|" + ("---|" if holm else "")]
    for r in rows:
        h = f" {f3(holm, 4)} |" if holm else ""
        out.append(f"| {LABEL.get(r['model'], r['model'])} minus {LABEL.get(r['ref'], r['ref'])} | {fci(r['diff'])} | "
                   f"{f3(r['delong'], 4)} |{h}")
    return out


def holm(ps):
    """Holm-adjusted p values (family as given)"""
    ps = np.asarray(ps, float)
    o = np.argsort(ps)
    m = len(ps)
    adj = np.empty(m)
    run = 0.0
    for r, i in enumerate(o):
        run = max(run, (m - r) * ps[i])
        adj[i] = min(1.0, run)
    return adj


# ------------------------------------------------------------------------------------------------ RQ2
def rq2_rows(W, y, thr, models, idx_fn=None):
    """W: rows model, patient_id, visit (1/2), p, fold. ICC(2,1) with bootstrap CI, mean |p1 - p2|, kappa at thr"""
    out = []
    for m in models:
        X = W[W.model == m].pivot_table(index="patient_id", columns="visit", values="p")
        F = W[W.model == m].drop_duplicates("patient_id").set_index("patient_id").fold
        X = X.dropna()
        if len(X) < 3:
            continue
        a, b = X[1].to_numpy(), X[2].to_numpy()
        fo = F.reindex(X.index).to_numpy() if F is not None else None
        ca, cb = classify(a, thr[m], fo), classify(b, thr[m], fo)
        yy = np.array([y[p] for p in X.index])
        idx = S.boot_idx(yy, B, SEED)
        out.append(dict(model=m, n=len(X), icc=S.ci([S.icc21(a[i], b[i]) for i in idx], S.icc21(a, b)),
                        mad=S.ci([np.abs(a[i] - b[i]).mean() for i in idx], float(np.abs(a - b).mean())),
                        kappa=S.ci([S.kappa(ca[i], cb[i]) for i in idx], S.kappa(ca, cb))))
    return out


def md_rq2(rows):
    out = ["| model | patients | ICC(2,1) (95% CI) | mean abs difference (95% CI) | Cohen's kappa at the threshold "
           "(95% CI) |", "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {LABEL.get(r['model'], r['model'])} | {r['n']} | {fci(r['icc'])} | {fci(r['mad'])} | "
                   f"{fci(r['kappa'])} |")
    return out


# ------------------------------------------------------------------------------------------------ 3-class
def macro_auc(c, p):
    return float(np.mean([S.auc((c == k).astype(int), p[:, k]) for k in range(3)]))


def three_class(cls, P3, models):
    """cls {patient: 0 wt / 1 mut-intact / 2 mut-codel / -1 partial}; P3 {model: DataFrame patient_id x p0,p1,p2}"""
    md = ["| model | patients (wt / mut-intact / codeleted) | macro-AUC (95% CI) | AUC wt | AUC mut-intact | "
          "AUC codeleted |", "|---|---|---|---|---|---|"]
    keep = {}
    for v in models:
        if v not in P3:
            continue
        V = P3[v]
        pid = sorted(p for p in V.index if cls.get(p, -1) >= 0)
        c = np.array([cls[p] for p in pid])
        p = V.loc[pid, ["p0", "p1", "p2"]].to_numpy()
        keep[v] = dict(zip(pid, p))
        idx = S.boot_idx(c, B, SEED)
        per = [S.auc((c == k).astype(int), p[:, k]) for k in range(3)]
        md.append(f"| {LABEL.get(v, v)} | {len(pid)} ({' / '.join(str(int((c == k).sum())) for k in range(3))}) | "
                  f"{fci(S.ci([macro_auc(c[i], p[i]) for i in idx], macro_auc(c, p)))} | "
                  f"{' | '.join(f3(x) for x in per)} |")
    if "armA" in keep and len(keep) > 1:
        md += ["", "| model | macro-AUC difference vs arm A (95% CI; paired) |", "|---|---|"]
        for v, d in keep.items():
            if v == "armA":
                continue
            pid = sorted(set(d) & set(keep["armA"]))
            c = np.array([cls[p] for p in pid])
            pv, pa = np.array([d[p] for p in pid]), np.array([keep["armA"][p] for p in pid])
            idx = S.boot_idx(c, B, SEED)
            md.append(f"| {LABEL.get(v, v)} | {fci(S.ci([macro_auc(c[i], pv[i]) - macro_auc(c[i], pa[i]) for i in idx], macro_auc(c, pv) - macro_auc(c, pa)))} |")
    return md


# ------------------------------------------------------------------------------------------------ section C / D
def mcnemar_exact(b, c):
    from scipy.stats import binomtest
    n = b + c
    return float(binomtest(b, n, 0.5).pvalue) if n > 0 else float("nan")


def section_C(P, y, thr, sources, models, title, min_patients=10):
    """P: rows model, base_scan, condition, patient_id, visit, fold, p. Visit 1. Expert vs automatic condition of the
    same pass. (i) mean |dp| with CI; (ii) AUROC expert / automatic, difference (paired CI), DeLong; (iii) crossings at
    the threshold split into corrections and new errors, exact McNemar (corrections vs new errors); between-model
    differences only from paired bootstrap comparisons. Returns markdown and the per-model arrays."""
    md, keep_all = [], {}
    for src in sources:
        md += [f"### {title}: {'eligible-fold model' if src == 'auto' else 'independent model'} masks", "",
               "| model | patients (IDH-mut) | AUROC expert | AUROC automatic | difference (95% CI) | DeLong p | mean abs dp "
               "(95% CI) | crossings | corrections | new errors | exact McNemar p |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        keep = {}
        for m in models:
            X = P[(P.model == m) & (P.visit == 1)].copy()
            X["cls"] = classify(X.p, thr[m], X.fold.to_numpy() if "fold" in X else None)
            ek = "expert_indep_pass" if src == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
            e = X[X.condition == ek].set_index("patient_id")
            u = X[X.condition == src].set_index("patient_id")
            pid = sorted(set(e.index) & set(u.index) & set(y))
            if len(pid) < min_patients:
                continue
            yy = np.array([y[p] for p in pid])
            pe, pa = e.loc[pid, "p"].to_numpy(), u.loc[pid, "p"].to_numpy()
            idx = S.boot_idx(yy, B, SEED)
            d = np.abs(pa - pe)
            ce, ca = e.loc[pid, "cls"].to_numpy(), u.loc[pid, "cls"].to_numpy()
            cr = ce != ca
            co = cr & (ca == yy)
            ne = cr & ~co
            keep[m] = (pid, yy, pe, pa)
            md.append(f"| {LABEL.get(m, m)} | {len(pid)} ({int(yy.sum())}) | {fci(S.auc_ci(yy, pe, idx))} | "
                      f"{fci(S.auc_ci(yy, pa, idx))} | {fci(S.auc_diff_ci(yy, pa, pe, idx))} | {f3(S.delong(yy, pa, pe), 4)} | "
                      f"{fci(S.ci([d[i].mean() for i in idx], d.mean()))} | {int(cr.sum())} | {int(co.sum())} | "
                      f"{int(ne.sum())} | {f3(mcnemar_exact(int(co.sum()), int(ne.sum())), 4)} |")
        if "armA" in keep and len(keep) > 1:
            md += ["", "Between models (other minus arm A; paired patient-level bootstrap, common patients):", "",
                   "| model | AUROC loss with automatic masks, difference (95% CI) | mean abs dp, difference (95% CI) |",
                   "|---|---|---|"]
            for m, (pid, yy, pe, pa) in keep.items():
                if m == "armA":
                    continue
                A = dict(zip(keep["armA"][0], zip(keep["armA"][2], keep["armA"][3])))
                com = [i for i, p in enumerate(pid) if p in A]
                yy2 = yy[com]
                ae = np.array([A[pid[i]][0] for i in com])
                aa = np.array([A[pid[i]][1] for i in com])
                me, ma = pe[com], pa[com]
                idx = S.boot_idx(yy2, B, SEED)
                loss = lambda i: (S.auc(yy2[i], me[i]) - S.auc(yy2[i], ma[i])) - (S.auc(yy2[i], ae[i]) - S.auc(yy2[i], aa[i]))  # noqa: E731
                dd = lambda i: np.abs(ma[i] - me[i]).mean() - np.abs(aa[i] - ae[i]).mean()  # noqa: E731
                allr = np.arange(len(yy2))
                md.append(f"| {LABEL.get(m, m)} | {fci(S.ci([loss(i) for i in idx], loss(allr)))} | "
                          f"{fci(S.ci([dd(i) for i in idx], dd(allr)))} |")
        md.append("")
        keep_all[src] = keep
    return md, keep_all


def voxel_count(x, col, scan):
    """one voxel count of mask_components.csv: integer text ("13"), or the same whole number written "13.0" (Phase A
    gather.py merges the condition jobs with pandas: a job column without any ";" list is read as float; final run
    final_20261218_2210, note of 19 Dec 2026). Anything that is not a whole, non-negative number stops Phase B."""
    try:
        v = float(x)
    except ValueError:
        v = float("nan")
    if not (np.isfinite(v) and v.is_integer() and v >= 0):
        sys.exit(f"mask_components.csv {col} of {scan}: '{x}' is not a whole voxel count: Phase B stopped")
    return int(v)


def component_voxels(E, P):
    vox = {}
    for r in E.itertuples():
        pre = "indep_" if getattr(r, "source", "auto") in ("indep",) or getattr(r, "mask", "") == "indep" else ""
        for kind, col in (("restoreET", "missed_voxels"), ("relabelET", "false_voxels")):
            v = [voxel_count(x, col, r.scan_id) for x in str(getattr(r, col)).split(";") if x not in ("", "nan")]
            names = sorted([c for c in P[P.base_scan == r.scan_id].condition.unique() if c.startswith(pre + kind + "_")],
                           key=lambda c: int(c.rsplit("_", 1)[1]))
            for c, n in zip(names, v):
                vox[(r.scan_id, c)] = n
    return vox


def section_D(P, E, y, thr, models, title):
    md = [f"### {title}", "",
          "| model | source | error | volume (voxels) | conditions | patients | median dp | mean abs dp per patient "
          "(95% CI) | classification changes | corrections | new errors | label |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    vox = component_voxels(E, P)
    for m in models:
        X = P[(P.model == m) & (P.visit == 1)].copy()
        X["cls"] = classify(X.p, thr[m], X.fold.to_numpy() if "fold" in X else None)
        X["y"] = X.patient_id.map(y)
        X = X[X.y.notna()]
        for src in ("auto", "indep"):
            base = X[X.condition == src].set_index("base_scan")
            if base.empty:
                continue
            pre = "" if src == "auto" else "indep_"
            for kind, lab in (("restoreET", "missed small ET restored"), ("relabelET", "false ET relabelled")):
                C = X[X.condition.str.startswith(pre + kind + "_")].copy()
                C = C[C.base_scan.isin(base.index)]
                if C.empty:
                    continue
                C["vox"] = [vox.get((s, c), np.nan) for s, c in zip(C.base_scan, C.condition)]
                C["dp"] = C.p.to_numpy() - base.loc[C.base_scan, "p"].to_numpy()
                C["chg"] = C.cls.to_numpy() != base.loc[C.base_scan, "cls"].to_numpy()
                for lo, hi in BINS:
                    G = C[(C.vox >= lo) & (C.vox <= hi)]
                    if G.empty:
                        continue
                    per = G.assign(a=G.dp.abs()).groupby("patient_id").agg(a=("a", "mean"), y=("y", "first"))
                    ix = S.boot_idx(per.y.to_numpy(), B, SEED)
                    co = G.chg & (G.cls == G.y)
                    md.append(f"| {LABEL.get(m, m)} | {src} | {lab} | {lo}-{hi if hi < 10 ** 9 else 'max'} | {len(G)} | "
                              f"{len(per)} | {f3(G.dp.median(), 4)} | "
                              f"{fci(S.ci([per.a.to_numpy()[i].mean() for i in ix], per.a.mean()), 4)} | "
                              f"{int(G.chg.sum())} | {int(co.sum())} | {int((G.chg & ~co).sum())} | "
                              f"exploratory{'; < 20 patients' if len(per) < 20 else ''} |")
    return md + [""]


# ------------------------------------------------------------------------------------------------ calibration
def _logit_fit(y, X, offset, iters=100):
    """unpenalised logistic regression by Newton-Raphson (IRLS); X includes the intercept column"""
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        eta = X @ b + offset
        mu = 1 / (1 + np.exp(-eta))
        w = mu * (1 - mu)
        g = X.T @ (y - mu)
        Hm = X.T @ (X * w[:, None])
        step = np.linalg.solve(Hm, g)
        b = b + step
        if np.max(np.abs(step)) < 1e-10:
            break
    return b


def calibration(y, p):
    """calibration intercept (logistic recalibration with logit(p) as offset), calibration slope (logit(p) as the
    only covariate), Brier score, reliability table by decile of predicted probability"""
    y, p = np.asarray(y, float), np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    lp = np.log(p / (1 - p))
    one = np.ones((len(y), 1))
    try:
        slope = float(_logit_fit(y, np.column_stack([one, lp]), np.zeros(len(y)))[1])
        inter = float(_logit_fit(y, one, lp)[0])
    except np.linalg.LinAlgError:
        slope = inter = float("nan")
    brier = float(np.mean((p - y) ** 2))
    q = pd.qcut(p, 10, labels=False, duplicates="drop")
    T = pd.DataFrame(dict(decile=q, p=p, y=y)).groupby("decile").agg(n=("y", "size"), mean_predicted=("p", "mean"),
                                                                     observed=("y", "mean"), events=("y", "sum"))
    return dict(intercept=inter, slope=slope, brier=brier), T.reset_index()


# ------------------------------------------------------------------------------------------------ E / K-c
def nri_idi(y, p_old, p_new):
    e, ne = y == 1, y == 0
    up, dn = p_new > p_old, p_new < p_old
    nri_e = up[e].mean() - dn[e].mean()
    nri_ne = dn[ne].mean() - up[ne].mean()
    idi = (p_new[e].mean() - p_old[e].mean()) - (p_new[ne].mean() - p_old[ne].mean())
    return np.array([nri_e + nri_ne, nri_e, nri_ne, idi])


def net_benefit(y, p, t):
    n = len(y)
    tp, fp = ((p >= t) & (y == 1)).sum(), ((p >= t) & (y == 0)).sum()
    return tp / n - fp / n * t / (1 - t)


def e_kc(X, yy, preds, out_csv=None):
    """X: patients; preds: {E_model1, E_model2_primary, E_secondary_armA, Kc_age, Kc_age_imaging, armA_as_is: arrays}"""
    idx = S.boot_idx(yy, B, SEED)
    md = ["| model | patients (IDH-mut) | AUROC (95% CI) |", "|---|---|---|"]
    for k, nm in (("E_model1", "model 1: age + time since surgery"),
                  ("E_model2_primary", "model 2: + imaging-only score (PRIMARY E line)"),
                  ("E_secondary_armA", "model 2': + arm A score (secondary E line)")):
        md.append(f"| {nm} | {len(yy)} ({int(yy.sum())}) | {fci(S.auc_ci(yy, preds[k], idx))} |")
    md += ["", "| comparison | AUROC difference (95% CI) | DeLong p |", "|---|---|---|"]
    for k, nm in (("E_model2_primary", "model 2 minus model 1 (imaging-only; primary)"),
                  ("E_secondary_armA", "model 2' minus model 1 (arm A; secondary)")):
        md.append(f"| {nm} | {fci(S.auc_diff_ci(yy, preds[k], preds['E_model1'], idx))} | "
                  f"{f3(S.delong(yy, preds[k], preds['E_model1']), 4)} |")
    est = nri_idi(yy, preds["Kc_age"], preds["Kc_age_imaging"])
    bs = np.array([nri_idi(yy[i], preds["Kc_age"][i], preds["Kc_age_imaging"][i]) for i in idx])
    md += ["", "| K-c quantity (age + imaging-only vs age) | estimate (95% CI) |", "|---|---|"]
    for j, nm in enumerate(["continuous NRI (total)", "NRI events (IDH-mutant)", "NRI non-events (IDH-wildtype)", "IDI"]):
        md.append(f"| {nm} | {fci(S.ci(bs[:, j], est[j]))} |")
    ts = np.round(np.arange(0.10, 0.901, 0.05), 2)
    rows = []
    for t in ts:
        r = dict(threshold=t, treat_all=net_benefit(yy, np.ones(len(yy)), t), treat_none=0.0,
                 age_only=net_benefit(yy, preds["Kc_age"], t),
                 age_plus_imaging_only=net_benefit(yy, preds["Kc_age_imaging"], t))
        if "armA_as_is" in preds:
            r["armA_as_is"] = net_benefit(yy, preds["armA_as_is"], t)
        rows.append(r)
    D = pd.DataFrame(rows)
    if out_csv:
        D.to_csv(out_csv, index=False)
    md += ["", "Net benefit (descriptive; no claim of clinical utility):", "",
           "| threshold probability | " + " | ".join(D.columns[1:]) + " |", "|---" * len(D.columns) + "|"]
    md += ["| " + " | ".join(f"{v:.2f}" if c == "threshold" else f"{v:.3f}" for c, v in r.items()) + " |"
           for r in D.to_dict("records")]
    return md, est
