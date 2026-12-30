"""Phase 1 gate reports (PREREGISTRATION.md "Phase 1", criteria in configs/phase1.yaml). Cross-validation folds only:
every number is computed from out-of-fold predictions (each validation fold predicted by the model trained on the
other four folds), pooled over the 5 folds; patient-level bootstrap 95% CIs. The held-out set is never read.
Primary metric: AUC of binary IDH (IDH-mutant vs wildtype; p = p1 + p2) on post-treatment scans; the 3-class
macro-AUC is secondary; pre-operative 1p/19q is exploratory.

  gate0  (laptop, CPU, expert masks; scripts/07_classical.sh) PRIMARY: age + radiomics vs age only on E2 (post-
         treatment) binary IDH, AUC difference with its 95% CI, PASS if the CI lies above 0. Also: every classical
         model per setting (E1 pre, E2 post, E5 joint) and cohort; the E5 cohort shortcut (pooled vs within-cohort,
         cohort-only floor); the paired pre/post analysis (RQ1) of the linked patients; results stratified by the
         treatment variables (sensitivity only: they are never model inputs).
  gate1  (Lambda) E2 seed 0: proposed vs B4 and vs age + radiomics: IDH AUC differences with CIs (best and last epoch).
  gate2  (Lambda) E2 seed 0: proposed vs abl3_no_supcon: IDH AUC difference; agreement of the two post-treatment
         time points (kappa of the predicted IDH status, mean |dp(IDH)|).
  rq3    (Lambda, after the nnU-Net masks) radiomics trained on expert-mask features applied to the clean
         out-of-fold nnU-Net mask features (OOF), all / clean / clean + unverified patients. Not part of Gate 0.
Each gate writes work/tables/phase1_<gate>*.csv and phase1_<gate>.md; phase1_report.md joins the gates that exist.
Note: the best epoch of a deep model is chosen on its validation fold, so best-epoch CV numbers are optimistic (the
same for every deep model); last-epoch numbers have no such choice. Classical models choose hyperparameters by inner
CV inside the training folds, and the Gate 0 models are fixed in advance (configs/phase1.yaml): no best-of-N choice.

Run:  python -m radiogenomics.phase1 gate0|gate1|gate2|rq3|report
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from . import metrics as M
from .clinical import scan_clinical
from .io_utils import load_yaml, paths, read_json
from .stats import cluster_bootstrap, kappa, mcnemar, paired_bootstrap_diff

ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"
P_COLS = ["p0", "p1", "p2"]


def fmt(e, lo=np.nan, hi=np.nan):
    if e is None or not np.isfinite(e):
        return "n/a"
    return f"{e:.3f}" + (f" [{lo:.3f}, {hi:.3f}]" if np.isfinite(lo) else "")


def idh_only(model):
    """classical models trained for binary IDH (classical.py --task idh): macro-AUC / 1p/19q AUC are not defined"""
    return str(model).endswith("__idh")


def patients_idh(d):
    u = d.drop_duplicates("patient_id")
    return f"wt {(u.target == 0).sum()} / mut {(u.target.isin([1, 2, -1])).sum()}"


def metric_row(d, n_boot, model, **keys):
    r = dict(keys, model=model, n_scans=len(d), n_patients=d.patient_id.nunique(), idh_classes=patients_idh(d),
             classes=" ".join(f"{c}:{(d.drop_duplicates('patient_id').target == c).sum()}" for c in (0, 1, 2, -1)))
    fns = [("idh_auc", M.idh_auc)] + ([] if idh_only(model) else [("macro_auc", M.macro_auc), ("codel_auc", M.codel_auc)])
    for k, fn in fns:
        e, lo, hi = cluster_bootstrap(d, fn, n=n_boot) if len(d) else (np.nan, np.nan, np.nan)
        r.update({k: e, f"{k}_lo": lo, f"{k}_hi": hi})
    if "fold" in d:
        per = [M.idh_auc(g) for _, g in d.groupby("fold")]
        r["fold_idh_auc_mean"], r["fold_idh_auc_sd"] = np.nanmean(per), np.nanstd(per)
    return r


def classical_cv(P, setting, suffix=""):
    out = {}
    for f in sorted(Path(P["work"]["predictions"], setting).glob(f"B_*/cv_predictions{suffix}.csv")):
        out[f.parent.name] = pd.read_csv(f)
    return out


def deep_cv(P, setting, variant, seed=0, which="best"):
    """out-of-fold validation predictions of a deep model: best epoch (val_predictions.csv) or last validation
    (val_all_epochs.csv); also the best-epoch position per fold"""
    man = pd.read_csv(P["work"]["manifest"])[["scan_id", "cohort", "timepoint"]]
    parts, missing, info = [], [], []
    for k in range(5):
        run = Path(P["work"]["runs"]) / setting / variant / f"fold{k}_seed{seed}"
        f = run / ("val_predictions.csv" if which == "best" else "val_all_epochs.csv")
        if not f.exists():
            missing.append(k)
            continue
        d = pd.read_csv(f)
        if which == "last":
            d = d.drop_duplicates(["epoch", "scan_id"], keep="last")
            d = d[d.epoch == d.epoch.max()]
        d = d.drop(columns=[c for c in ("cohort", "timepoint") if c in d]).merge(man, on="scan_id", how="left")
        d["fold"] = k
        parts.append(d)
        if (run / "log.csv").exists() and (run / "config.json").exists():
            log = pd.read_csv(run / "log.csv").drop_duplicates("epoch", keep="last")
            cfgj = read_json(run / "config.json")
            n_ep = cfgj["args"].get("epochs") or cfgj["cfg"]["train"]["epochs"]
            col = "val_" + cfgj["cfg"]["train"].get("select_metric", "idh_auc")
            col = col if col in log else "val_idh_auc"
            v = log.dropna(subset=[col]) if col in log else pd.DataFrame()
            if len(v):
                b = int(v.loc[v[col].idxmax(), "epoch"])
                info.append(dict(fold=k, best_epoch=b, epochs=n_ep, done=int(log.epoch.max()) + 1,
                                 best_fraction=(b + 1) / n_ep))
    return (pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()), missing, pd.DataFrame(info)


def diff_line(a, b, label, n_boot):
    """IDH AUC of b - a on the scans both predicted"""
    est, lo, hi, p = paired_bootstrap_diff(a, b, M.idh_auc, n=n_boot)
    n = a.scan_id.isin(b.scan_id).sum()
    return est, lo, hi, f"{label}: {fmt(est, lo, hi)} (bootstrap p {fmt(p)}, {n} scans)"


def per_patient(d):
    return d.groupby("patient_id")[P_COLS + ["target"]].mean()


def paired_stats(pre, post, **keys):
    """pre/post per patient (mean probabilities), binary IDH: predicted mutant if p1 + p2 >= 0.5"""
    j = pre.join(post, lsuffix="_pre", rsuffix="_post", how="inner")
    j = j[j.target_pre >= -1]
    y = (j.target_pre != 0).astype(int).to_numpy()
    r = dict(keys, n_patients=len(j), idh_classes=f"wt {(y == 0).sum()} / mut {(y == 1).sum()}")
    if j.empty:
        return r
    sp, sq = (j.p1_pre + j.p2_pre).to_numpy(), (j.p1_post + j.p2_post).to_numpy()
    cp, cq = (sp >= 0.5).astype(int), (sq >= 0.5).astype(int)
    n01, n10, p = mcnemar(cp == y, cq == y)
    auc = lambda s: roc_auc_score(y, s) if y.min() != y.max() else np.nan  # noqa: E731
    r.update(acc_pre=(cp == y).mean(), acc_post=(cq == y).mean(),
             kappa_pre_post=kappa(cp, cq) if len(set(cp) | set(cq)) > 1 else np.nan,
             correct_pre_only=n01, correct_post_only=n10, p_mcnemar=p, idh_auc_pre=auc(sp), idh_auc_post=auc(sq),
             mean_abs_dp_idh=float(np.abs(sp - sq).mean()))
    return r


def cv_patients(P, group=None):
    pat = pd.read_csv(P["work"]["patients"])
    pat = pat[pat.split.str.startswith("fold")]
    return set(pat[pat.cohort_group == group].patient_id) if group else set(pat.patient_id)


def clean_scans(P):
    ov = Path(P["work"]["manifest"]).with_name("brats_overlap.csv")
    if not ov.exists():
        return None
    d = pd.read_csv(ov)
    return d.set_index("scan_id").clean if "clean" in d else None


def strata(P, d, n_boot, **keys):
    """IDH AUC within strata of the treatment variables (sensitivity analysis; never model inputs)"""
    c = scan_clinical(pd.read_csv(P["work"]["manifest"]))
    x = d.merge(c[["scan_id", "since_surgery_days", "rt_before", "chemo_before", "on_treatment"]], on="scan_id",
                how="left")
    med = x.since_surgery_days.median()
    x["since_surgery"] = np.where(x.since_surgery_days.isna(), "unknown",
                                  np.where(x.since_surgery_days < med, f"< {med:.0f} d", f">= {med:.0f} d"))
    rows = []
    for var in ("since_surgery", "rt_before", "chemo_before", "on_treatment"):
        for lev, g in x.groupby(var):
            e, lo, hi = cluster_bootstrap(g, M.idh_auc, n=n_boot)
            rows.append(dict(keys, variable=var, level=lev, n_scans=len(g), n_patients=g.patient_id.nunique(),
                             idh_classes=patients_idh(g), idh_auc=e, idh_auc_lo=lo, idh_auc_hi=hi))
    return rows


# ------------------------------------------------------------------------------------------------------------- gate 0
def gate0(P, cfg, n_boot, out):
    G = cfg["gate0"]
    rows = []
    for S in ("E1", "E2", "E5"):
        for model, d in classical_cv(P, S).items():
            groups = [(c, d[d.cohort == c]) for c in sorted(d.cohort.unique())]
            if d.cohort.nunique() > 1:
                groups.append(("pooled", d))
            rows += [metric_row(g, n_boot, model, setting=S, cohort=c) for c, g in groups]
    T = pd.DataFrame(rows)
    if T.empty:
        raise SystemExit("no cv_predictions.csv found: run scripts/07_classical.sh first")
    T.to_csv(out / "phase1_gate0_models.csv", index=False)

    # primary: age + radiomics vs age only, E2 post-treatment, binary IDH
    e2 = classical_cv(P, G["setting"])
    md = ["## Gate 0: age + radiomics vs age only (post-treatment, binary IDH, CV folds, expert masks)", ""]
    verdict = "NOT EVALUATED"
    if G["model"] in e2 and G["reference"] in e2:
        a = e2[G["reference"]][e2[G["reference"]].cohort == G["cohort"]]
        b = e2[G["model"]][e2[G["model"]].cohort == G["cohort"]]
        est, lo, hi, line = diff_line(a, b, f"AUC {G['model']} - {G['reference']}", n_boot)
        auc_a, auc_b = cluster_bootstrap(a, M.idh_auc, n=n_boot), cluster_bootstrap(b, M.idh_auc, n=n_boot)
        ok = np.isfinite(lo) and lo > 0
        verdict = (f"{'PASS' if ok else 'FAIL'}: {G['cohort']} IDH AUC age + radiomics {fmt(*auc_b)} vs age only "
                   f"{fmt(*auc_a)}; difference {fmt(est, lo, hi)} (criterion: lower CI bound > 0)")
        md += [f"- {line}", f"- patients: {patients_idh(b)}"]
    else:
        missing = [m for m in (G["model"], G["reference"]) if m not in e2]
        verdict += f" (missing predictions: {missing})"
    md += ["", f"**Gate 0 verdict: {verdict}**", ""]

    md += ["### All classical models (CV folds; IDH AUC primary, 3-class macro-AUC secondary)", "",
           "`__idh` = trained for binary IDH; `__subtype` = 3-class (its IDH AUC uses p1 + p2). E1 PDGM 1p/19q AUC: "
           "exploratory (13 codeleted patients).", "",
           "| setting | model | cohort | scans | patients (IDH) | IDH AUC [95% CI] | per-fold IDH AUC | macro-AUC | "
           "1p/19q AUC |", "|---|---|---|---|---|---|---|---|---|"]
    for _, r in T.iterrows():
        md.append(f"| {r.setting} | {r.model} | {r.cohort} | {r.n_scans} | {r.n_patients} ({r.idh_classes}) | "
                  f"{fmt(r.idh_auc, r.idh_auc_lo, r.idh_auc_hi)} | {fmt(r.get('fold_idh_auc_mean'))} +- "
                  f"{fmt(r.get('fold_idh_auc_sd'))} | {fmt(r.get('macro_auc', np.nan), r.get('macro_auc_lo', np.nan), r.get('macro_auc_hi', np.nan))} | "
                  f"{fmt(r.get('codel_auc', np.nan))} |")
    md.append("")

    # cohort shortcut (E5): pooled vs within-cohort AUC, and the cohort-only floor
    e5 = T[T.setting == "E5"]
    if len(e5):
        md += ["### Cohort shortcut (E5)", "", "pooled = both cohorts together; the cohort-only model uses cohort "
               "membership alone (its AUC within a cohort is 0.5 in each fold).", "",
               "| model | pooled IDH AUC | PDGM IDH | ALPTDG IDH |", "|---|---|---|---|"]
        for m, g in e5.groupby("model"):
            gi = g.set_index("cohort")
            v = lambda c: fmt(gi.loc[c, "idh_auc"]) if c in gi.index else "n/a"  # noqa: E731
            md.append(f"| {m} | {v('pooled')} | {v(PDGM)} | {v(ALP)} |")
        md.append("")

    # paired pre/post (linked patients in the CV folds), RQ1
    both = cv_patients(P, "both")
    pr = []
    e1, e5d = classical_cv(P, "E1"), classical_cv(P, "E5")
    for m in sorted(set(e1) & set(e2)):
        pre = per_patient(e1[m][(e1[m].cohort == PDGM) & e1[m].patient_id.isin(both)])
        post = per_patient(e2[m][(e2[m].cohort == ALP) & e2[m].patient_id.isin(both)])
        pr.append(paired_stats(pre, post, models=f"E1 {m} (pre) / E2 {m} (post)"))
    for m, d in e5d.items():
        d = d[d.patient_id.isin(both)]
        pr.append(paired_stats(per_patient(d[d.cohort == PDGM]), per_patient(d[d.cohort == ALP]),
                               models=f"E5 {m} (same model)"))
    PR = pd.DataFrame(pr)
    PR.to_csv(out / "phase1_gate0_paired.csv", index=False)
    md += ["### Paired pre/post (RQ1): linked patients in the CV folds, binary IDH", "",
           f"{len(both)} linked patients in the CV folds; post-treatment probability = mean over the two time points; "
           "predicted IDH-mutant if p >= 0.5. Few IDH-mutant paired patients: descriptive.", ""]
    if len(PR):
        md += ["| models | patients | acc pre | acc post | kappa pre/post | McNemar p | IDH AUC pre | IDH AUC post | "
               "mean abs dp(IDH) |", "|---|---|---|---|---|---|---|---|---|"]
        for _, r in PR.iterrows():
            md.append(f"| {r.models} | {r.n_patients} ({r.get('idh_classes', '')}) | {fmt(r.get('acc_pre'))} | "
                      f"{fmt(r.get('acc_post'))} | {fmt(r.get('kappa_pre_post'))} | {fmt(r.get('p_mcnemar'))} | "
                      f"{fmt(r.get('idh_auc_pre'))} | {fmt(r.get('idh_auc_post'))} | {fmt(r.get('mean_abs_dp_idh'))} |")
        md.append("")

    # sensitivity: strata of the treatment variables (never model inputs)
    st = []
    for m in (G["model"], G["reference"]):
        if m in e2:
            st += strata(P, e2[m][e2[m].cohort == G["cohort"]], n_boot, model=m)
    ST = pd.DataFrame(st)
    ST.to_csv(out / "phase1_gate0_strata.csv", index=False)
    md += ["### Sensitivity: IDH AUC by treatment strata (post-treatment; treatment variables are not model inputs)",
           "", "Strata are descriptive: treatment follows the genotype, so a stratum can hold few IDH-mutant patients.",
           ""]
    if len(ST):
        md += ["| model | variable | level | scans | patients (IDH) | IDH AUC [95% CI] |", "|---|---|---|---|---|---|"]
        for _, r in ST.iterrows():
            md.append(f"| {r.model} | {r.variable} | {r.level} | {r.n_scans} | {r.n_patients} ({r.idh_classes}) | "
                      f"{fmt(r.idh_auc, r.idh_auc_lo, r.idh_auc_hi)} |")
    return md


# ---------------------------------------------------------------------------------------------- RQ3 (after the masks)
def rq3(P, cfg, n_boot, out):
    cl = clean_scans(P)
    rq = []
    for S in ("E2", "E5"):
        ex_all, oof_all = classical_cv(P, S), classical_cv(P, S, "_OOF")
        for m in sorted(set(ex_all) & set(oof_all)):
            ex, oo = ex_all[m], oof_all[m]
            for coh in sorted(set(oo.cohort)):
                subsets = [("all", None)]
                if cl is not None:
                    subsets += [("clean", {"yes"}), ("clean+unverified", {"yes", "unverified"})]
                for name, ok in subsets:
                    keep = oo.scan_id if ok is None else oo.scan_id[oo.scan_id.map(cl).isin(ok)]
                    a = ex[(ex.cohort == coh) & ex.scan_id.isin(keep)]
                    b = oo[(oo.cohort == coh) & oo.scan_id.isin(keep)]
                    if a.empty or b.empty:
                        continue
                    est, lo, hi, p = paired_bootstrap_diff(a, b, M.idh_auc, n=n_boot)
                    j = a.merge(b, on="scan_id", suffixes=("_ex", "_oof"))
                    rq.append(dict(setting=S, model=m, cohort=coh, subset=name, n_scans=len(j),
                                   n_patients=j.patient_id_ex.nunique(), idh_auc_expert=M.idh_auc(a),
                                   idh_auc_oof=M.idh_auc(b), diff=est, diff_lo=lo, diff_hi=hi, p=p,
                                   macro_auc_expert=np.nan if idh_only(m) else M.macro_auc(a),
                                   macro_auc_oof=np.nan if idh_only(m) else M.macro_auc(b),
                                   mean_abs_dp_idh=float(((j.p1_ex + j.p2_ex) - (j.p1_oof + j.p2_oof)).abs().mean())))
    RQ = pd.DataFrame(rq)
    RQ.to_csv(out / "phase1_rq3_radiomics.csv", index=False)
    md = ["## RQ3 at the radiomics level: trained on expert-mask features, applied to OOF nnU-Net mask features", "",
          "clean = patients whose OOF mask comes from a fold model that saw none of the patient's scans "
          "(brats_overlap.py); unverified = no BraTS match found.", ""]
    if len(RQ):
        md += ["| setting | model | cohort | subset | scans (patients) | IDH AUC expert | IDH AUC OOF | "
               "difference [95% CI] | mean abs dp(IDH) |", "|---|---|---|---|---|---|---|---|---|"]
        for _, r in RQ.iterrows():
            md.append(f"| {r.setting} | {r.model} | {r.cohort} | {r.subset} | {r.n_scans} ({r.n_patients}) | "
                      f"{fmt(r.idh_auc_expert)} | {fmt(r.idh_auc_oof)} | {fmt(r['diff'], r.diff_lo, r.diff_hi)} "
                      f"| {fmt(r.mean_abs_dp_idh)} |")
    else:
        md.append("no cv_predictions_OOF.csv found (RQ3=1 bash scripts/07_classical.sh after the OOF features)")
    return md


# ---------------------------------------------------------------------------------------------------- gates 1 and 2
def deep_block(P, setting, variants, cohorts, n_boot):
    rows, preds, notes = [], {}, []
    for v in variants:
        for which in ("best", "last"):
            d, missing, info = deep_cv(P, setting, v, which=which)
            if missing:
                notes.append(f"{setting} {v}: folds {missing} missing ({which} epoch)")
            if d.empty:
                continue
            preds[(v, which)] = d
            for c in cohorts:
                g = d[d.cohort == c]
                if len(g):
                    rows.append(metric_row(g, n_boot, v, setting=setting, epoch=which, cohort=c,
                                           folds=5 - len(missing)))
            if which == "best" and len(info):
                late = info[info.best_fraction > load_yaml("phase1.yaml")["epochs_check"]["late_best_fraction"]]
                notes.append(f"{setting} {v}: best epochs {info.best_epoch.tolist()} of {info.epochs.iloc[0]}"
                             + (f"; LATE in folds {late.fold.tolist()}: raise epochs before the grid" if len(late)
                                else ""))
    return pd.DataFrame(rows), preds, notes


def table_md(T):
    md = ["| model | epoch | cohort | folds | scans | patients (IDH) | IDH AUC [95% CI] | macro-AUC [95% CI] | "
          "1p/19q AUC |", "|---|---|---|---|---|---|---|---|---|"]
    for _, r in T.iterrows():
        md.append(f"| {r.model} | {r.epoch} | {r.cohort} | {r.folds} | {r.n_scans} | {r.n_patients} ({r.idh_classes}) "
                  f"| {fmt(r.idh_auc, r.idh_auc_lo, r.idh_auc_hi)} | "
                  f"{fmt(r.get('macro_auc', np.nan), r.get('macro_auc_lo', np.nan), r.get('macro_auc_hi', np.nan))} | "
                  f"{fmt(r.get('codel_auc', np.nan))} |")
    return md


def comparator(P, setting, name, which, preds, cohort):
    if name.startswith("B_"):
        d = classical_cv(P, setting).get(name)
    else:
        d = preds.get((name, which))
    return None if d is None else d[d.cohort == cohort]


def gate1(P, cfg, n_boot, out):
    G = cfg["gate1"]
    deep = [m for m in G["compare_with"] if not m.startswith("B_")]
    T, preds, notes = deep_block(P, G["setting"], ["proposed"] + deep, [G["cohort"]], n_boot)
    T.to_csv(out / "phase1_gate1.csv", index=False)
    md = ["## Gate 1: proposed vs B4 and vs age + radiomics (E2, seed 0, CV folds, binary IDH)", ""] + table_md(T)
    md += [""] + [f"- {n}" for n in notes]
    verdicts = []
    for which in ("best", "last"):
        if ("proposed", which) not in preds:
            continue
        pp = preds[("proposed", which)]
        pp = pp[pp.cohort == G["cohort"]]
        res = []
        for c in G["compare_with"]:
            cd = comparator(P, G["setting"], c, which, preds, G["cohort"])
            if cd is None or cd.empty:
                md.append(f"- {c}: predictions missing")
                continue
            e, lo, hi, line = diff_line(cd, pp, f"proposed - {c} ({which} epoch)", n_boot)
            md.append(f"- {line}")
            clear = np.isfinite(lo) and lo > 0
            ok = e >= G["min_diff"] and (clear or not G.get("require_ci_above_zero", False))
            res.append((c, ok, clear))
        if res:
            verdicts.append(f"{which} epoch: {'PASS' if all(r[1] for r in res) and len(res) == len(G['compare_with']) else 'FAIL'} ("
                            + "; ".join(f"vs {n}: {'yes' if y else 'no'}{', clear' if c else ''}" for n, y, c in res)
                            + ")")
    md += ["", "**Gate 1 verdict: " + (" | ".join(verdicts) if verdicts else "NOT EVALUATED (runs missing)")
           + "** (decision on the best-epoch line; the last-epoch line shows the size of the epoch-choice optimism)"]
    return md


def agreement(d):
    """ALPTDG time point 1 vs time point 2 of the same patients: kappa of the predicted IDH status, mean |dp(IDH)|"""
    x = d[d.cohort == ALP].copy()
    x["tp"] = pd.to_numeric(x.timepoint, errors="coerce")
    a, b = x[x.tp == 1].set_index("patient_id"), x[x.tp == 2].set_index("patient_id")
    k = a.index.intersection(b.index)
    a, b = a.loc[k], b.loc[k]
    if a.empty:
        return dict(n=0, kappa=np.nan, mean_abs_dp_idh=np.nan), None
    sa, sb = (a.p1 + a.p2).to_numpy(), (b.p1 + b.p2).to_numpy()
    ca, cb = (sa >= 0.5).astype(int), (sb >= 0.5).astype(int)
    kp = kappa(ca, cb) if len(set(ca) | set(cb)) > 1 else np.nan
    return dict(n=len(a), kappa=kp, mean_abs_dp_idh=float(np.abs(sa - sb).mean())), np.abs(sa - sb)


def gate2(P, cfg, n_boot, out):
    G = cfg["gate2"]
    T, preds, notes = deep_block(P, G["setting"], ["proposed", G["ablation"]], [G["cohort"]], n_boot)
    T.to_csv(out / "phase1_gate2.csv", index=False)
    md = [f"## Gate 2: SupCon loss ({G['setting']} proposed vs {G['ablation']}, seed 0, CV folds, binary IDH)", ""]
    md += table_md(T) + [""] + [f"- {n}" for n in notes]
    rows, verdict = [], "NOT EVALUATED (runs missing)"
    for which in ("best", "last"):
        if ("proposed", which) not in preds or (G["ablation"], which) not in preds:
            continue
        pp, ab = preds[("proposed", which)], preds[(G["ablation"], which)]
        e, lo, hi, line = diff_line(ab[ab.cohort == G["cohort"]], pp[pp.cohort == G["cohort"]],
                                    f"proposed - {G['ablation']}, {G['cohort']} IDH AUC ({which} epoch)", n_boot)
        md.append(f"- {line}")
        rp, xp = agreement(pp)
        ra, xa = agreement(ab)
        rows += [dict(epoch=which, model="proposed", **rp), dict(epoch=which, model=G["ablation"], **ra)]
        dk = rp["kappa"] - ra["kappa"] if np.isfinite(rp["kappa"]) and np.isfinite(ra["kappa"]) else np.nan
        ddp = rp["mean_abs_dp_idh"] - ra["mean_abs_dp_idh"]
        ci = ""
        if xp is not None and xa is not None and len(xp) == len(xa) and len(xp) > 1:
            rng = np.random.default_rng(0)
            bs = [(xp[i] - xa[i]).mean() for i in (rng.integers(0, len(xp), len(xp)) for _ in range(n_boot))]
            ci = f" [{np.quantile(bs, .025):.3f}, {np.quantile(bs, .975):.3f}]"
        md.append(f"- agreement time 1 vs time 2 ({which} epoch, {rp['n']} patients): kappa proposed "
                  f"{fmt(rp['kappa'])} vs {fmt(ra['kappa'])}; mean abs dp(IDH) proposed {fmt(rp['mean_abs_dp_idh'])} "
                  f"vs {fmt(ra['mean_abs_dp_idh'])} (difference {fmt(ddp)}{ci})")
        if which == "best":
            better = [("time-point kappa higher", np.isfinite(dk) and dk > 0),
                      ("time-point dp lower", np.isfinite(ddp) and ddp < 0)]
            ok_auc = e > G["min_auc_diff"]
            clear = np.isfinite(lo) and lo > 0
            ok = ok_auc or any(b for _, b in better)
            verdict = (f"{'PASS' if ok else 'FAIL'} (IDH AUC difference {fmt(e, lo, hi)}: "
                       f"{'better' if ok_auc else 'not better'}{', clear' if clear else ', not clear (CI includes 0)'}"
                       + "; " + "; ".join(f"{n}: {'yes' if b else 'no'}" for n, b in better) + ")")
    pd.DataFrame(rows).to_csv(out / "phase1_gate2_agreement.csv", index=False)
    md += ["", f"**Gate 2 verdict: {verdict}**"]
    return md


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gate", choices=["gate0", "gate1", "gate2", "rq3", "report"])
    a = ap.parse_args()
    P = paths()
    cfg = load_yaml("phase1.yaml")
    n_boot = int(load_yaml("experiments.yaml")["statistics"]["bootstrap"])
    out = Path(P["work"]["tables"])
    out.mkdir(parents=True, exist_ok=True)
    if a.gate != "report":
        md = {"gate0": gate0, "gate1": gate1, "gate2": gate2, "rq3": rq3}[a.gate](P, cfg, n_boot, out)
        (out / f"phase1_{a.gate}.md").write_text("\n".join(md) + "\n")
        print("\n".join(md))
    parts = [(out / f"phase1_{g}.md").read_text() for g in ("gate0", "gate1", "gate2", "rq3")
             if (out / f"phase1_{g}.md").exists()]
    (out / "phase1_report.md").write_text("# Phase 1 report (CV folds only; criteria: configs/phase1.yaml)\n\n"
                                          + "\n\n".join(parts))
    print("\nreport:", out / "phase1_report.md")


if __name__ == "__main__":
    main()
