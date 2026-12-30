"""Amendment (draft of 2026-12-03), analyses C, D, E on the DEVELOPMENT patients (Mac; Gate 0 environment).
  C  paired accuracy vs robustness per model and mask source: AUROC expert / automatic, difference (paired bootstrap CI,
     DeLong), mean |dp|, crossings split into corrections and new errors; between-model comparisons (bootstrap CIs)
  D  false vs missed enhancing lesions by component volume (11-50 / 51-200 / > 200 voxels): dp separated from a change
     of classification; patients counted once; exploratory throughout, "< 20 patients" added when fewer than 20 patients
     (2026-12-06: the bootstrap also resamples rows whose patients are all of one IDH class; before, such rows got no
     resampling and a CI equal to the estimate)
  Region ablation (arm A, deterministic pass c, --ablation): exploratory; reported only with the supervisors' approval
  E  imaging beyond age + time since surgery, cross-fitted on the same 5 development folds (both models fitted on four
     folds, the fifth predicted): model 1 age + time since surgery; model 2 the same + the out-of-fold IMAGING-ONLY score
     (primary); secondary: + the combined MRI-age score (arm A); pooled out-of-fold AUROC, paired bootstrap CI, DeLong
  K-c net reclassification and decision curves (descriptive; optional addition (c) of protocol v6 section 10.4):
     cross-fitted age-only vs age + imaging-only score (same folds as E); continuous NRI (events / non-events), IDI,
     patient-level bootstrap CIs; net benefit at threshold probabilities 0.10-0.90 (treat all, age, age + imaging-only,
     arm A as is)
  J  3-class WHO 2021 subtype (secondary endpoint of protocol v6): macro-AUC one-vs-rest of the deep models' 3-class head
     (p0 wildtype, p1 mutant 1p/19q-intact, p2 mutant codeleted), expert masks, visit 1, out of fold, mean over seeds;
     fully labelled patients only (partially labelled patients excluded, as in v6); bootstrap CI stratified by class;
     paired differences vs arm A. No radiomics 3-class out-of-fold predictions exist (Gate 0 produced binary IDH only)
Inputs: --deep  deterministic predictions (g12.detinf: detinf_predictions.csv)
        --rad   radiomics predictions per condition (amend_mac.py rq3rad: rq3_radiomics_predictions[_indep].csv, any number)
        --errors condition error tables (detinf_errors.csv or rq3_errors*.csv)
Test mode: --shuffled-labels SEED permutes the IDH labels across patients (code test only; marked in the report).
  python amend_analyses.py --deep ... --rad ... --errors ... --out <dir> [--shuffled-labels 4242]"""
import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd

from g12 import stats as S

H = Path.home()
B, SEED = 2000, 2026
INP = H / "paper2_amend_bundle" / "inputs"
G0RUN = Path(os.environ.get("G0_RUN", H / "paper2_gate0_lambda/gate0v6_20261129_1213"))
RAD, VOL = "radiomics+age__nested", "volumetric+age__logreg"
BINS = [(11, 50), (51, 200), (201, 10 ** 9)]


def f3(x, d=3):
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def fci(t, d=3):
    return f"{f3(t[0], d)} ({f3(t[1], d)} to {f3(t[2], d)})"


XCHECK = {}


def load(a):
    D = pd.concat([pd.read_csv(f) for f in a.deep])
    if a.deep_indep:                  # pass d (independent masks): its own expert condition, used for the indep comparisons
        DI = pd.concat([pd.read_csv(f) for f in a.deep_indep])
        k = ["variant", "base_scan", "seed"]
        m = D[D.condition == "expert"].merge(DI[DI.condition == "expert"], on=k, suffixes=("_c", "_d"))
        XCHECK.update(n=len(m), max_abs_diff=float((m.p_mut_c - m.p_mut_d).abs().max()) if len(m) else float("nan"),
                      bit_identical=bool(len(m) and (m.p_mut_c == m.p_mut_d).all()))
        DI = DI[DI.condition.str.startswith("indep") | (DI.condition == "expert")]
        DI = DI.assign(condition=DI.condition.replace({"expert": "expert_indep_pass"}))
        D = pd.concat([D[~D.condition.str.startswith("indep")], DI])
    D = D.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()
    D = D.rename(columns={"variant": "model", "p_mut": "p"})
    R = pd.concat([pd.read_csv(f) for f in a.rad]) if a.rad else pd.DataFrame(columns=D.columns)
    R = R.rename(columns={"scan_id": "base_scan", "p_mut": "p"})[D.columns.tolist()] if len(R) else R
    P = pd.concat([D, R], ignore_index=True).drop_duplicates(["model", "base_scan", "condition"])
    E = pd.concat([pd.read_csv(f).pipe(lambda x: x if "source" in x.columns else x.assign(source="auto"))
                   for f in a.errors])
    E = E.assign(source=E.source.fillna("auto")).drop_duplicates(["scan_id", "source"])   # eligible-fold and indep rows
    L = pd.read_csv(INP / "labels_dev.csv")
    y = dict(zip(L.patient_id, L.idh_binary))
    if a.shuffled_labels is not None:
        ks = sorted(y)
        v = [y[k] for k in ks]
        y = dict(zip(ks, np.random.default_rng(a.shuffled_labels).permutation(v)))
    return P, E, y


def thresholds(P, model, y):
    """per outer fold: Youden threshold of the pooled expert-condition predictions (visit 1) of the other four folds"""
    X = P[(P.model == model) & (P.condition == "expert") & (P.visit == 1)]
    if model in (RAD, VOL) and X.patient_id.nunique() < 150:     # radiomics: Gate 0 out-of-fold predictions (189)
        O = pd.read_parquet(G0RUN / "outputs/gate0_TRUE/oof_UCSF-ALPTDG.parquet")
        X = O.assign(p=O[model])[["patient_id", "fold", "p"]]
    return {k: S.youden(X[X.fold != k].patient_id.map(y), X[X.fold != k].p) for k in range(5)}


def wide(P, model, visit, y, thr):
    X = P[(P.model == model) & (P.visit == visit)].copy()
    X["cls"] = (X.p >= X.fold.map(thr)).astype(int)
    X["y"] = X.patient_id.map(y)
    return X


def analysis_C(P, y, sources):
    md = ["## C. Paired accuracy vs robustness (descriptive)", ""]
    models = [m for m in ("armA", RAD, VOL, "armC", "robust") if m in set(P.model)]
    for src in sources:
        md += [f"### Mask source: {'eligible fold (Stage 4)' if src == 'auto' else 'independent model'}", "",
               "| model | patients (IDH-mut) | AUROC expert | AUROC automatic | difference (95% CI) | DeLong p | mean abs dp "
               "(95% CI) | crossings | corrections | new errors |", "|---|---|---|---|---|---|---|---|---|---|"]
        keep = {}
        for m in models:
            X = wide(P, m, 1, y, thresholds(P, m, y))
            ek = "expert_indep_pass" if src == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
            e = X[X.condition == ek].set_index("patient_id")       # expert from the same deterministic pass
            u = X[X.condition == src].set_index("patient_id")
            pid = sorted(set(e.index) & set(u.index))
            if len(pid) < 10:
                continue
            yy = np.array([y[p] for p in pid])
            pe, pa = e.loc[pid, "p"].to_numpy(), u.loc[pid, "p"].to_numpy()
            idx = S.boot_idx(yy, B, SEED)
            d = np.abs(pa - pe)
            cr = e.loc[pid, "cls"].to_numpy() != u.loc[pid, "cls"].to_numpy()
            co = cr & (u.loc[pid, "cls"].to_numpy() == yy)
            keep[m] = (pid, yy, pe, pa)
            md.append(f"| {m} | {len(pid)} ({int(yy.sum())}) | {fci(S.auc_ci(yy, pe, idx))} | {fci(S.auc_ci(yy, pa, idx))} | "
                      f"{fci(S.auc_diff_ci(yy, pa, pe, idx))} | {f3(S.delong(yy, pa, pe), 4)} | "
                      f"{fci(S.ci([d[i].mean() for i in idx], d.mean()))} | {int(cr.sum())} | {int(co.sum())} | {int((cr & ~co).sum())} |")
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
                ae = np.array([A[pid[i]][0] for i in com]); aa = np.array([A[pid[i]][1] for i in com])
                me, ma = pe[com], pa[com]
                idx = S.boot_idx(yy2, B, SEED)
                loss = lambda i: (S.auc(yy2[i], me[i]) - S.auc(yy2[i], ma[i])) - (S.auc(yy2[i], ae[i]) - S.auc(yy2[i], aa[i]))  # noqa: E731
                dd = lambda i: np.abs(ma[i] - me[i]).mean() - np.abs(aa[i] - ae[i]).mean()  # noqa: E731
                allr = np.arange(len(yy2))
                md.append(f"| {m} | {fci(S.ci([loss(i) for i in idx], loss(allr)))} | {fci(S.ci([dd(i) for i in idx], dd(allr)))} |")
        md.append("")
    return md


def analysis_D(P, E, y):
    md = ["## D. False vs missed enhancing lesions by component volume (exploratory)", "",
          "Exploratory throughout (amendment section D); rows with fewer than 20 patients are also labelled \"< 20 "
          "patients\". Mean abs dp per patient: patients with several components counted once (mean over their "
          "components); cluster bootstrap (patients resampled with all their components; 2,000, stratified by IDH; rows "
          "whose patients are all of one IDH class are resampled without stratification).", "",
          "| model | source | error | volume (voxels) | conditions | patients | median dp | mean abs dp per patient "
          "(95% CI) | classification changes | corrections | new errors | label |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    vox = {}
    for r in E.itertuples():
        pre = "indep_" if getattr(r, "source", "auto") == "indep" else ""
        for kind, col in (("restoreET", "missed_voxels"), ("relabelET", "false_voxels")):
            v = [int(x) for x in str(getattr(r, col)).split(";") if x not in ("", "nan")]
            names = sorted([c for c in P[P.base_scan == r.scan_id].condition.unique() if c.startswith(pre + kind + "_")],
                           key=lambda c: int(c.rsplit("_", 1)[1]))
            for c, n in zip(names, v):
                vox[(r.scan_id, c)] = n
    for m in [m for m in ("armA", RAD, VOL, "armC", "robust") if m in set(P.model)]:
        X = wide(P, m, 1, y, thresholds(P, m, y))
        for src in ("auto", "indep"):
            base = X[X.condition == src].set_index("base_scan")
            if base.empty:
                continue
            pre = "" if src == "auto" else "indep_"
            for kind, lab in (("restoreET", "missed small ET restored"), ("relabelET", "false ET relabelled")):
                C = X[X.condition.str.startswith(pre + kind + "_")].copy()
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
                    ix = S.boot_idx(per.y.to_numpy(), B, SEED)     # one IDH class: plain patient bootstrap (fix 2026-12-06)
                    co = G.chg & (G.cls == G.y)
                    md.append(f"| {m} | {src} | {lab} | {lo}-{hi if hi < 10 ** 9 else 'max'} | {len(G)} | {len(per)} | "
                              f"{f3(G.dp.median(), 4)} | {fci(S.ci([per.a.to_numpy()[i].mean() for i in ix], per.a.mean()), 4)} | "
                              f"{int(G.chg.sum())} | {int(co.sum())} | {int((G.chg & ~co).sum())} | "
                              f"exploratory{'; < 20 patients' if len(per) < 20 else ''} |")
    return md + [""]


def analysis_ablation(path, y):
    """region ablation of arm A from the deterministic pass c (detinf_ablation.csv): dp = P(IDH-mutant) with the region
    token replaced by the absent-region token minus P with all regions; per patient mean over the 3 seeds; visit 1"""
    X = pd.read_csv(path)
    X = X[(X.variant == "armA") & (X.visit == 1)]
    X = X.groupby(["patient_id", "region"]).apply(lambda g: (g.p_ablated - g.p_full).mean()).rename("d").reset_index()
    md = ["## Region ablation, arm A (deterministic pass c; exploratory; reported only with the supervisors' approval)", "",
          "dp = P(IDH-mutant) with the region token replaced by the absent-region token minus P(IDH-mutant) with all "
          "regions; expert masks; first examination; mean over the 3 seeds of each patient's out-of-fold models; "
          "development patients. Exploratory, with no causal or biological interpretation (amendment section G). "
          "Patient-level bootstrap 95% CIs (2,000): stratified by IDH for all patients and for the difference; within the "
          "class for the class means. Supersedes the stage-6 region ablation (mixed-precision inference).", "",
          "| region | patients (IDH-mut) | mean dp (95% CI) | mean abs dp (95% CI) | mean dp IDH-mutant (95% CI) | "
          "mean dp IDH-wildtype (95% CI) | mutant minus wildtype (95% CI) |", "|---|---|---|---|---|---|---|"]
    for reg in [r for r in ("ET", "NETC", "RC", "SNFH", "ring", "whole") if r in set(X.region)]:
        g = X[X.region == reg]
        yy = g.patient_id.map(y).to_numpy()
        d = g.d.to_numpy()
        ix = S.boot_idx(yy, B, SEED)
        dm, dw = d[yy == 1], d[yy == 0]
        im, iw = S.boot_idx(np.ones(len(dm)), B, SEED), S.boot_idx(np.zeros(len(dw)), B, SEED)
        diff = lambda i: d[i][yy[i] == 1].mean() - d[i][yy[i] == 0].mean()  # noqa: E731
        md.append(f"| {reg} | {len(d)} ({int(yy.sum())}) | {fci(S.ci([d[i].mean() for i in ix], d.mean()))} | "
                  f"{fci(S.ci([np.abs(d[i]).mean() for i in ix], np.abs(d).mean()))} | "
                  f"{fci(S.ci([dm[i].mean() for i in im], dm.mean()))} | {fci(S.ci([dw[i].mean() for i in iw], dw.mean()))} | "
                  f"{fci(S.ci([diff(i) for i in ix], diff(np.arange(len(d)))))} |")
    return md + [""]


def analysis_E(P, y):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    md = ["## E. Imaging beyond age and time since surgery (descriptive; development folds)", "",
          "| score added | patients (IDH-mut) | AUROC model 1 (age + time since surgery) | AUROC model 2 (+ score) | "
          "difference (95% CI) | DeLong p |", "|---|---|---|---|---|---|"]
    T = pd.read_parquet(G0RUN / "outputs/tables/strata_dev.parquet")[["scan_id", "since_surgery_days"]]
    A = pd.read_parquet(G0RUN / "outputs/tables/age_dev.parquet")[["scan_id", "age"]]
    O = pd.read_parquet(G0RUN / "outputs/gate0_TRUE/oof_UCSF-ALPTDG.parquet")
    for name, model in (("imaging-only score (arm A without age; PRIMARY)", "imaging_only"),
                        ("combined MRI-age score (arm A; secondary: incremental value of the combined score)", "armA")):
        X = P[(P.model == model) & (P.condition == "expert") & (P.visit == 1)][["patient_id", "fold", "base_scan", "p"]]
        X = X.rename(columns={"p": "s"})
        if X.patient_id.nunique() < 150:
            md.append(f"| {name} | not available | | | | |")
            continue
        X = X.merge(T, left_on="base_scan", right_on="scan_id", how="left").merge(A, on="scan_id", how="left")
        X["y"] = X.patient_id.map(y)
        p0, p1 = np.full(len(X), np.nan), np.full(len(X), np.nan)
        for k in range(5):
            tr, te = (X.fold != k).to_numpy(), (X.fold == k).to_numpy()
            med = X.loc[tr, "since_surgery_days"].median()              # imputation within the training folds
            Z = X.assign(tss=X.since_surgery_days.fillna(med))
            for cols, out in ((["age", "tss"], p0), (["age", "tss", "s"], p1)):
                m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(Z.loc[tr, cols], Z.y[tr])
                out[te] = m.predict_proba(Z.loc[te, cols])[:, 1]
        yy = X.y.to_numpy()
        idx = S.boot_idx(yy, B, SEED)
        md.append(f"| {name} | {len(X)} ({int(yy.sum())}) | {fci(S.auc_ci(yy, p0, idx))} | {fci(S.auc_ci(yy, p1, idx))} | "
                  f"{fci(S.auc_diff_ci(yy, p1, p0, idx))} | {f3(S.delong(yy, p1, p0), 4)} |")
    return md + ["", "Time since surgery: clinical, only in this sensitivity analysis; never an input of the primary model.", ""]


def crossfit(X, cols_sets, y):
    """5-fold cross-fitting on the development folds: each model fitted on four folds predicts the fifth"""
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    outs = [np.full(len(X), np.nan) for _ in cols_sets]
    for k in range(5):
        tr, te = (X.fold != k).to_numpy(), (X.fold == k).to_numpy()
        for cols, out in zip(cols_sets, outs):
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(X.loc[tr, cols], y[tr])
            out[te] = m.predict_proba(X.loc[te, cols])[:, 1]
    return outs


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


def analysis_K(P, y, out):
    md = ["## K-c. Net reclassification and decision curves (descriptive; development folds)", "",
          "Cross-fitted on the 5 development folds: model 1 = age only, model 2 = age + out-of-fold imaging-only score "
          "(logistic regression, refitted on four folds, fifth predicted). Event = IDH-mutant. Continuous NRI: events "
          "with a higher and non-events with a lower probability under model 2. Patient-level bootstrap (2,000, stratified "
          "by IDH). Descriptive only: no test, no claim of clinical utility.", ""]
    A = pd.read_parquet(G0RUN / "outputs/tables/age_dev.parquet")[["scan_id", "age"]]
    X = P[(P.model == "imaging_only") & (P.condition == "expert") & (P.visit == 1)][["patient_id", "fold", "base_scan", "p"]]
    if X.patient_id.nunique() < 150:
        return md + ["Imaging-only predictions not available.", ""]
    X = X.rename(columns={"p": "s"}).merge(A, left_on="base_scan", right_on="scan_id", how="left").reset_index(drop=True)
    yy = X.patient_id.map(y).to_numpy().astype(int)
    p_age, p_img = crossfit(X, (["age"], ["age", "s"]), yy)
    W = P[(P.model == "armA") & (P.condition == "expert") & (P.visit == 1)].set_index("patient_id").p
    p_arm = X.patient_id.map(W).to_numpy().astype(float)
    idx = S.boot_idx(yy, B, SEED)
    est = nri_idi(yy, p_age, p_img)
    bs = np.array([nri_idi(yy[i], p_age[i], p_img[i]) for i in idx])
    md += [f"Patients: {len(yy)} ({int(yy.sum())} IDH-mutant).", "",
           "| quantity (model 2 vs model 1) | estimate (95% CI) |", "|---|---|"]
    for j, nm in enumerate(["continuous NRI (total)", "NRI events (IDH-mutant)", "NRI non-events (IDH-wildtype)",
                            "IDI"]):
        md.append(f"| {nm} | {fci(S.ci(bs[:, j], est[j]))} |")
    ts = np.round(np.arange(0.10, 0.901, 0.05), 2)
    rows = []
    for t in ts:
        r = dict(threshold=t, treat_all=net_benefit(yy, np.ones(len(yy)), t), treat_none=0.0,
                 age_only=net_benefit(yy, p_age, t), age_plus_imaging_only=net_benefit(yy, p_img, t))
        if np.isfinite(p_arm).all():
            r["armA_as_is"] = net_benefit(yy, p_arm, t)
        rows.append(r)
    D = pd.DataFrame(rows)
    D.to_csv(out / "decision_curve_dev.csv", index=False)
    md += ["", "Net benefit (decision curve; arm A probabilities used as they are, not recalibrated):", "",
           "| threshold probability | " + " | ".join(D.columns[1:]) + " |", "|---" * len(D.columns) + "|"]
    md += ["| " + " | ".join(f"{v:.2f}" if c == "threshold" else f"{v:.3f}" for c, v in r.items()) + " |"
           for r in D.to_dict("records")]
    return md + [""]


def analysis_J(a, shuffled):
    md = ["## J. 3-class WHO 2021 subtype (secondary endpoint; development folds)", "",
          "Macro-AUC = mean of the three one-vs-rest AUROCs (wildtype vs rest with p0, mutant 1p/19q-intact vs rest with "
          "p1, mutant codeleted vs rest with p2); expert masks, first examination, out of fold, mean over seeds; fully "
          "labelled patients only. Bootstrap 2,000 resamples stratified by class; differences vs arm A paired.", ""]
    D = pd.concat([pd.read_csv(f) for f in a.deep])
    if not {"p0", "p1", "p2"} <= set(D.columns):
        return md + ["3-class probabilities not in the predictions (p0, p1, p2 missing).", ""]
    D = D[(D.condition == "expert") & (D.visit == 1)].dropna(subset=["p0", "p1", "p2"]).groupby(["variant", "patient_id"])[["p0", "p1", "p2"]].mean()
    L = pd.read_csv(INP / "labels_dev.csv")
    cls = {r.patient_id: (0 if r.idh == "wildtype" else 1 if r.codel == "intact" else 2 if r.codel == "codeleted" else -1)
           for r in L.itertuples()}
    if shuffled is not None:
        ks = sorted(cls)
        cls = dict(zip(ks, np.random.default_rng(shuffled).permutation([cls[k] for k in ks])))
    def macro(c, p):                                                                    # noqa: E306
        return np.mean([S.auc((c == k).astype(int), p[:, k]) for k in range(3)])
    keep, res = {}, []
    for v in [m for m in ("armA", "armC", "robust", "imaging_only") if m in D.index.get_level_values(0)]:
        V = D.loc[v]
        pid = sorted(p for p in V.index if cls.get(p, -1) >= 0)
        c = np.array([cls[p] for p in pid])
        p = V.loc[pid, ["p0", "p1", "p2"]].to_numpy()
        keep[v] = dict(zip(pid, p))
        idx = S.boot_idx(c, B, SEED)
        per = [S.auc((c == k).astype(int), p[:, k]) for k in range(3)]
        res.append(f"| {v} | {len(pid)} ({' / '.join(str(int((c == k).sum())) for k in range(3))}) | "
                   f"{fci(S.ci([macro(c[i], p[i]) for i in idx], macro(c, p)))} | {' | '.join(f3(x) for x in per)} |")
    md += ["| model | patients (wt / mut-intact / codeleted) | macro-AUC (95% CI) | AUC wt | AUC mut-intact | "
           "AUC codeleted |", "|---|---|---|---|---|---|"] + res
    if "armA" in keep and len(keep) > 1:
        md += ["", "| model | macro-AUC difference vs arm A (95% CI; paired) |", "|---|---|"]
        for v, d in keep.items():
            if v == "armA":
                continue
            pid = sorted(set(d) & set(keep["armA"]))
            c = np.array([cls[p] for p in pid])
            pv, pa = np.array([d[p] for p in pid]), np.array([keep["armA"][p] for p in pid])
            idx = S.boot_idx(c, B, SEED)
            md.append(f"| {v} | {fci(S.ci([macro(c[i], pv[i]) - macro(c[i], pa[i]) for i in idx], macro(c, pv) - macro(c, pa)))} |")
    return md + ["", "Partially labelled patients (IDH-mutant, 1p/19q unknown) are excluded from the 3-class metrics (v6).", ""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deep", nargs="+", required=True)
    ap.add_argument("--deep-indep", nargs="*", default=[], help="pass d: detinf_predictions.csv of the independent pass")
    ap.add_argument("--rad", nargs="*", default=[])
    ap.add_argument("--errors", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--shuffled-labels", type=int, default=None)
    ap.add_argument("--ablation", default=None, help="pass c: detinf_ablation.csv (region ablation, arm A)")
    a = ap.parse_args()
    P, E, y = load(a)
    sources = [s for s in ("auto", "indep") if s in set(P.condition)]
    head = ["# REPORT AMENDMENT C, D, E, K-c, J (development patients)", ""]
    if a.shuffled_labels is not None:
        head += [f"**CODE TEST WITH SHUFFLED LABELS (permutation seed {a.shuffled_labels}): no result in this file has any "
                 "meaning.**", ""]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if XCHECK:
        head += ["## Cross-check of the two deterministic passes", "",
                 f"Expert-mask predictions present in both passes (eligible-fold c, independent d): {XCHECK['n']} rows; "
                 f"bit-identical: {XCHECK['bit_identical']}; maximum absolute difference {XCHECK['max_abs_diff']:.3g}. "
                 "Each comparison uses the probabilities of one pass only.", ""]
    md = head + analysis_C(P, y, sources) + analysis_D(P, E, y) + analysis_E(P, y) + analysis_K(P, y, out) + \
        analysis_J(a, a.shuffled_labels) + (analysis_ablation(a.ablation, y) if a.ablation else [])
    f = out / ("REPORT_AMEND_DEV_SHUFFLED_TEST.md" if a.shuffled_labels is not None else "REPORT_AMEND_DEV.md")
    if a.shuffled_labels is not None and (out / "decision_curve_dev.csv").exists():
        (out / "decision_curve_dev.csv").rename(out / "decision_curve_dev_SHUFFLED_TEST.csv")
    f.write_text("\n".join(md))
    print("written", f)


if __name__ == "__main__":
    main()
