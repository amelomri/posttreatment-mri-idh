"""REPORT_STAGE6_DEV.md (Mac): segmentation-robust model, RQ3 on the development patients, XAI (conditional), frozen
final thresholds. Rules: PREREGISTRATION.md "Final stage (stage 6)" B1-B3, C(b). Called by stage6_mac.py report."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from g12 import stats as S

H = Path.home()
G12 = H / "paper2_gate12_results" / "MERGED"
G0OOF = Path(__import__("os").environ["G0_RUN"]) / "outputs" / "gate0_TRUE" / "oof_UCSF-ALPTDG.parquet"
INP = H / "paper2_stage6_bundle" / "inputs"
RAD, VOL = "radiomics+age__nested", "volumetric+age__logreg"
B, SEED = 2000, 2026


def f3(x, d=3):
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{d}f}"


def fci(t, d=3):
    return f"{f3(t[0], d)} ({f3(t[1], d)} to {f3(t[2], d)})"


def oof(variant, roots, visit=1):
    fr = []
    for r in roots:
        for f in Path(r).glob(f"jobs/train__{variant}__true__f*_s*/oof_predictions.csv"):
            d = pd.read_csv(f)
            d = d[d.visit == visit]
            fr.append(d.assign(seed=int(f.parent.name[-1]), p=d.p1 + d.p2)[["patient_id", "fold", "seed", "p"]])
    if not fr:
        return None
    D = pd.concat(fr).drop_duplicates(["patient_id", "seed"])
    W = D.pivot_table(index=["patient_id", "fold"], columns="seed", values="p")
    W.columns = [f"p_s{c}" for c in W.columns]
    W["p"] = W.mean(1)
    return W.reset_index()


def fold_thresholds(P, y_of):
    """outer fold k: Youden threshold of the pooled out-of-fold predictions of the other four folds"""
    return {k: S.youden(P[P.fold != k].patient_id.map(y_of), P[P.fold != k].p) for k in range(5)}


def mcnemar(a_ok, b_ok):
    n01, n10 = int((a_ok & ~b_ok).sum()), int((~a_ok & b_ok).sum())
    return 1.0 if n01 + n10 == 0 else binomtest(n01, n01 + n10, 0.5).pvalue


def rq3_model(Pm, thr, y_of, visit):
    """Pm: predictions of one model (scan_id base, condition, patient_id, fold, visit, p). Returns summary rows."""
    P = Pm[Pm.visit == visit].copy()
    P["cls"] = (P.p >= P.fold.map(thr)).astype(int)
    P["y"] = P.patient_id.map(y_of)
    E = P[P.condition == "expert"].set_index("patient_id")
    A = P[P.condition == "auto"].set_index("patient_id")
    pid = sorted(set(E.index) & set(A.index))
    y = np.array([y_of[p] for p in pid])
    d = A.loc[pid, "p"].to_numpy() - E.loc[pid, "p"].to_numpy()
    idx = S.boot_idx(y, B, SEED)
    cross = A.loc[pid, "cls"].to_numpy() != E.loc[pid, "cls"].to_numpy()
    corr = cross & (A.loc[pid, "cls"].to_numpy() == y)
    out = dict(n=len(pid), n_mut=int(y.sum()), median_d=np.median(d), q1=np.percentile(d, 25), q3=np.percentile(d, 75),
               mean_abs=S.ci([np.abs(d[i]).mean() for i in idx], np.abs(d).mean()), cross=int(cross.sum()),
               corrections=int(corr.sum()), errors=int((cross & ~corr).sum()),
               mcnemar=mcnemar(E.loc[pid, "cls"].to_numpy() == y, A.loc[pid, "cls"].to_numpy() == y),
               absd=pd.Series(np.abs(d), index=pid))
    att = {}
    for kind in ("restoreET", "relabelET"):
        C = P[P.condition.str.startswith(kind + "_")]
        if C.empty:
            att[kind] = None
            continue
        C = C.merge(A[["p", "cls"]].rename(columns={"p": "p_auto", "cls": "cls_auto"}), left_on="patient_id",
                    right_index=True)
        dd = C.p - C.p_auto
        cr = C.cls != C.cls_auto
        co = cr & (C.cls == C.y)
        per = pd.DataFrame(dict(pid=C.patient_id, a=dd.abs(), y=C.y)).groupby("pid").agg(a=("a", "mean"), y=("y", "first"))
        ix = S.boot_idx(per.y.to_numpy(), B, SEED)
        att[kind] = dict(n_cond=len(C), n_pat=C.patient_id.nunique(), median_d=float(dd.median()),
                         mean_abs=S.ci([per.a.to_numpy()[i].mean() for i in ix], per.a.mean()), cross=int(cr.sum()),
                         corrections=int(co.sum()), errors=int((cr & ~co).sum()))
    return out, att


def report(roots, OUT):
    roots = [Path(r) for r in roots]
    L = pd.read_csv(INP / "labels_dev.csv")
    y_of = dict(zip(L.patient_id, L.idh_binary))
    md = ["# REPORT STAGE 6, development part (final stage of protocol v6; development patients only)", "",
          f"written {pd.Timestamp.now():%Y-%m-%d %H:%M} on the Mac. Rules: PREREGISTRATION.md \"Final stage (stage 6)\" "
          "(frozen before the run). Descriptive: no decision rule. Patient-level bootstrap 95% CIs (2000, stratified by "
          "IDH); visit 1 = first post-treatment examination.", ""]
    # ---------------------------------------------------------------- B1 robust model
    A, R = oof("armA", [G12]), oof("robust", roots)
    md += ["## 1. Segmentation-robust model (out-of-fold, expert masks)", ""]
    if R is None or len(R) < 189 or A is None:
        md += [f"robust runs incomplete ({0 if R is None else len(R)} of 189 patients)", ""]
    else:
        M = A.merge(R, on=["patient_id", "fold"], suffixes=("_A", "_R"))
        y = M.patient_id.map(y_of).to_numpy()
        idx = S.boot_idx(y, B, SEED)
        md += ["| model | AUROC visit 1 (95% CI) | per seed |", "|---|---|---|",
               f"| arm A | {fci(S.auc_ci(y, M.p_A, idx))} | " + ", ".join(f3(S.auc(y, M[c])) for c in M if c.startswith("p_s") and c.endswith("_A")) + " |",
               f"| robust | {fci(S.auc_ci(y, M.p_R, idx))} | " + ", ".join(f3(S.auc(y, M[c])) for c in M if c.startswith("p_s") and c.endswith("_R")) + " |",
               "", f"Robust minus arm A: {fci(S.auc_diff_ci(y, M.p_R, M.p_A, idx))}; DeLong p {f3(S.delong(y, M.p_R, M.p_A), 4)}.", ""]
        rows = []
        for r in roots:
            for f in sorted(r.glob("jobs/train__robust__true__f*_s*/metrics.json")):
                m = json.loads(f.read_text())
                rows.append(f"| {f.parent.name} | {r.name} | {m['best_epoch']} | {f3(m['best_inner_auc'])} | "
                            f"{f3(m['outer_first_exam_auc'])} | {f3(m['minutes'], 1)} |")
        md += ["| run | instance folder | best epoch | inner AUROC | outer-fold AUROC | minutes |", "|---|---|---|---|---|---|"] + rows + [""]
    # ---------------------------------------------------------------- B2 RQ3
    main = next((r for r in roots if (r / "jobs/post__rq3/DONE").exists()), None)
    radf = OUT / "rq3_radiomics_predictions.csv"
    md += ["## 2. RQ3 on the development patients (eligible fold-model masks)", ""]
    if main is None or not radf.exists():
        md += [f"not available (deep RQ3: {'yes' if main else 'no'}; radiomics RQ3: {'yes' if radf.exists() else 'no'})", ""]
    else:
        q = main / "jobs/post__rq3"
        Er = pd.read_csv(q / "rq3_errors.csv")
        Em = pd.read_csv(OUT / "rq3_errors_mac.csv") if (OUT / "rq3_errors_mac.csv").exists() else None
        same = Em is not None and Er.set_index("scan_id")[["n_missed_small_ET", "false_ET"]].sort_index().equals(
            Em.set_index("scan_id")[["n_missed_small_ET", "false_ET"]].sort_index())
        K = pd.read_csv(q / "rq3_expert_check.csv")
        Rc = pd.read_csv(OUT / "rq3_radiomics_checks.csv")
        for v in (1, 2):
            e = Er[Er.visit == v]
            md.append(f"- visit {v}: {len(e)} examinations; missed small ET in {int(e.missed_small_ET.sum())} "
                      f"({int(e.n_missed_small_ET.sum())} components); false ET in {int(e.false_ET.sum())} "
                      f"({int(e.n_false_ET_components.sum())} components); whole-lesion Dice median {f3(e.dice_whole.median())}")
        md += [f"- checks: Lambda and Mac masks give the same error counts: {'yes' if same else 'NO'}; deep expert "
               f"condition vs stored out-of-fold max |diff| {f3(K.max_abs_diff.max(), 4)}; radiomics refits vs Gate 0 "
               f"out-of-fold max |diff| {f3(Rc.max_abs_diff_vs_gate0.max(), 6)}; expert-condition features vs Gate 0 "
               f"table max |diff| {f3(Rc.expert_feature_max_abs_diff.iloc[0], 6)}", ""]
        Pd = pd.read_csv(q / "rq3_predictions.csv")
        Pd = Pd.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()
        Pd = Pd.rename(columns={"variant": "model", "p_mut": "p"})
        Pr = pd.read_csv(radf).rename(columns={"p_mut": "p", "scan_id": "base_scan"})
        P = pd.concat([Pd, Pr[Pd.columns]], ignore_index=True)
        O0 = pd.read_parquet(G0OOF)
        srcs = {"armA": A, "robust": R, RAD: O0.assign(p=O0[RAD]), VOL: O0.assign(p=O0[VOL])}
        res = {}
        for v in (1, 2):
            md += [f"### Visit {v}{' (main set)' if v == 1 else ' (descriptive)'}", "",
                   "Combined effect (automatic minus expert mask):", "",
                   "| model | patients (IDH-mut) | median dp (IQR) | mean abs dp (95% CI) | crossings | corrections | "
                   "introduced errors | McNemar p |", "|---|---|---|---|---|---|---|---|"]
            att_rows = []
            for m in ("armA", "robust", RAD, VOL):
                if srcs[m] is None or m not in set(P.model):
                    continue
                o, att = rq3_model(P[P.model == m], fold_thresholds(srcs[m], y_of), y_of, v)
                res[(m, v)] = o
                md.append(f"| {m} | {o['n']} ({o['n_mut']}) | {f3(o['median_d'])} ({f3(o['q1'])} to {f3(o['q3'])}) | "
                          f"{fci(o['mean_abs'])} | {o['cross']} | {o['corrections']} | {o['errors']} | {f3(o['mcnemar'], 4)} |")
                for kind, a in att.items():
                    if a:
                        att_rows.append(f"| {m} | {kind} | {a['n_cond']} ({a['n_pat']}) | {f3(a['median_d'])} | "
                                        f"{fci(a['mean_abs'])} | {a['cross']} | {a['corrections']} | {a['errors']} |")
            md += ["", "Attributable effect (one error corrected, minus the automatic mask):", "",
                   "| model | correction | conditions (patients) | median dp | mean abs dp per patient (95% CI) | "
                   "crossings | corrections | introduced errors |", "|---|---|---|---|---|---|---|---|"]
            md += att_rows or ["| none | | | | | | | |"]
            if ("armA", v) in res and ("robust", v) in res:
                a_, r_ = res[("armA", v)]["absd"], res[("robust", v)]["absd"]
                pid = sorted(set(a_.index) & set(r_.index))
                yy = np.array([y_of[p] for p in pid])
                dif = r_.loc[pid].to_numpy() - a_.loc[pid].to_numpy()
                ix = S.boot_idx(yy, B, SEED)
                md += ["", f"Robust minus arm A, mean abs dp (combined effect): {fci(S.ci([dif[i].mean() for i in ix], dif.mean()))}"]
            md.append("")
    # ---------------------------------------------------------------- C(b) XAI
    md += ["## 3. XAI (exploratory; CONDITIONAL: reported only if the supervisors approve)", ""]
    xa = main / "jobs/post__xai/xai_region_ablation.csv" if main else None
    if xa is not None and xa.exists():
        X = pd.read_csv(xa)
        X = X.groupby(["patient_id", "region"]).apply(lambda g: (g.p_ablated - g.p_full).mean()).rename("d").reset_index()
        md += ["Region ablation, arm A (dp = p with the region token replaced by the absent-region token minus p; mean "
               "over seeds; visit 1):", "", "| region | mean dp (95% CI) | mean abs dp (95% CI) | mean dp IDH-mut | "
               "mean dp IDH-wt |", "|---|---|---|---|---|"]
        for reg, g in X.groupby("region"):
            yy = g.patient_id.map(y_of).to_numpy()
            d = g.d.to_numpy()
            ix = S.boot_idx(yy, B, SEED)
            md.append(f"| {reg} | {fci(S.ci([d[i].mean() for i in ix], d.mean()))} | "
                      f"{fci(S.ci([np.abs(d[i]).mean() for i in ix], np.abs(d).mean()))} | {f3(d[yy == 1].mean())} | "
                      f"{f3(d[yy == 0].mean())} |")
        md.append("")
    xv = OUT / "xai_volumetric.csv"
    if xv.exists():
        V = pd.read_csv(xv)
        md += ["Volumetric + age, standardised coefficients (all 189; bootstrap 95% CI, 2000 refits):", "",
               "| feature | coefficient (95% CI) | selected in |", "|---|---|---|"]
        md += [f"| {r.feature} | {f3(r.coef_std)} ({f3(r.ci_low)} to {f3(r.ci_high)}) | {r.selected_fraction:.0%} |"
               for r in V.itertuples()] + [""]
    # ---------------------------------------------------------------- A2 thresholds
    tf = OUT / "final_thresholds.json"
    md += ["## 4. Frozen final-test thresholds (Youden, pooled out-of-fold development predictions)", ""]
    if tf.exists():
        T = json.loads(tf.read_text())
        md += ["| model | threshold | source |", "|---|---|---|"] + [
            f"| {m} | {f3(t['threshold'], 4) if t['threshold'] is not None else 'n/a'} | {t['source']} |"
            for m, t in T["thresholds"].items()] + ["", f"final_thresholds.json written {T['written']}", ""]
    (OUT / "REPORT_STAGE6_DEV.md").write_text("\n".join(md))
    print("written", OUT / "REPORT_STAGE6_DEV.md")
