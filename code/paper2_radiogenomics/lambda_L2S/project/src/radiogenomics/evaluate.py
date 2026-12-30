"""Results tables from the prediction files (Metrics and statistics).

  main_results.csv     every setting x model x mask x test cohort: IDH AUC (primary), macro-AUC, 1p/19q AUC, balanced accuracy,
                       Brier, ECE; patient-level bootstrap 95% CIs (fold-averaged probabilities of seed 0, or of the
                       mean over seeds when several exist); mean +- SD of macro-AUC over seeds
  comparisons.csv      proposed vs the comparison models on the primary endpoint (E2, UCSF-ALPTDG held-out, binary
                       IDH AUC): paired bootstrap difference and DeLong p, Holm-corrected over the primary comparisons
                       (experiments.yaml: age + radiomics and B4); the 3-class macro-AUC difference as secondary
                       Models trained for binary IDH (classical `__idh`) get the IDH AUC only.
  paired_E3.csv        same-patient pre vs post: kappa of the predicted subtype, McNemar on correctness, both
                       accuracies (post-treatment probabilities averaged over the patient's post-treatment scans)
  robustness_E6.csv    AUC by mask source, and the mean absolute change of p(IDH-mutant) relative to the expert-mask
                       prediction, overall and in scans with each segmentation error type; all scans and the clean
                       patients only (no fold model of the mask saw the patient, brats_overlap.py)
  Settings tested on several cohorts also get "pooled" rows (cohort shortcut: compare B_cohort_only).
Run:  python -m radiogenomics.evaluate
"""
from pathlib import Path

import numpy as np
import pandas as pd

from . import metrics as M
from .io_utils import load_yaml, paths
from .stats import cluster_bootstrap, delong, holm, kappa, mcnemar, paired_bootstrap_diff


def load_predictions(root):
    out = []
    for f in Path(root).glob("*/*/seed*_*.csv"):
        setting, model = f.parent.parent.name, f.parent.name
        seed, mask = f.stem.split("_", 1)
        d = pd.read_csv(f)
        d["setting"], d["model"], d["seed"], d["mask"] = setting, model, int(seed[4:]), mask
        out.append(d)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def seed_mean(d):
    keys = ["scan_id", "patient_id", "target", "cohort"]
    return d.groupby(keys, as_index=False)[["p0", "p1", "p2"]].mean()


def with_pooled(pred):
    """adds cohort "pooled" rows for settings tested on several cohorts (E5, E6): the pooled AUC next to the AUC within
    each cohort shows how much a model gains from cohort membership alone (compare B_cohort_only)"""
    multi = pred.groupby(["setting", "model", "mask"]).cohort.transform("nunique") > 1
    return pd.concat([pred, pred[multi].assign(cohort="pooled")], ignore_index=True)


def main_table(pred, n_boot):
    rows = []
    for (s, m, mask, coh), d in with_pooled(pred).groupby(["setting", "model", "mask", "cohort"]):
        avg = seed_mean(d)
        r = dict(setting=s, model=m, mask=mask, cohort=coh, n_scans=len(avg), n_patients=avg.patient_id.nunique(),
                 n_seeds=d.seed.nunique())
        for k, fn in M.ALL.items():
            if str(m).endswith("__idh") and k != "idh_auc":   # binary model: the 3-class metrics are not defined
                r.update({k: np.nan, f"{k}_lo": np.nan, f"{k}_hi": np.nan})
                continue
            est, lo, hi = cluster_bootstrap(avg, fn, n=n_boot)
            r.update({k: est, f"{k}_lo": lo, f"{k}_hi": hi})
        per_seed = [M.idh_auc(g) for _, g in d.groupby("seed")]
        r["idh_auc_seed_mean"], r["idh_auc_seed_sd"] = np.nanmean(per_seed), np.nanstd(per_seed)
        rows.append(r)
    return pd.DataFrame(rows)


def comparisons(pred, E, n_boot, pred_root):
    prim = pred[(pred.setting == "E2") & (pred["mask"] == "expert") & (pred.cohort == "UCSF-ALPTDG")]
    if "proposed" not in set(prim.model):
        return pd.DataFrame()
    primary = list(E["statistics"]["primary_comparisons"])       # fixed in advance (no best-of-N choice)
    ref = seed_mean(prim[prim.model == "proposed"])
    rows = []
    for m in sorted(set(prim.model) - {"proposed"}):
        oth = seed_mean(prim[prim.model == m])
        est, lo, hi, p = paired_bootstrap_diff(oth, ref, M.idh_auc, n=n_boot)
        j = ref.merge(oth, on=["scan_id", "target"], suffixes=("", "_o"))
        j = j[j.target >= -1]
        _, _, p_idh = delong(j.target != 0, j.p1 + j.p2, j.p1_o + j.p2_o)
        sec = (paired_bootstrap_diff(oth, ref, M.macro_auc, n=n_boot)[0] if not str(m).endswith("__idh") else np.nan)
        rows.append(dict(model=m, diff_idh_auc=est, lo=lo, hi=hi, p_bootstrap=p, p_delong_idh=p_idh,
                         diff_macro_auc=sec, primary=m in primary))
    df = pd.DataFrame(rows)
    if len(df) and df.primary.any():
        df.loc[df.primary, "p_holm"] = holm(df.loc[df.primary, "p_bootstrap"].to_numpy())
    return df


def paired(pred):
    d = pred[(pred.setting == "E3") & (pred["mask"] == "expert")]
    rows = []
    for m, g in d.groupby("model"):
        a = seed_mean(g)
        pre = a[a.cohort == "UCSF-PDGM"].groupby("patient_id")[["p0", "p1", "p2", "target"]].mean()
        post = a[a.cohort == "UCSF-ALPTDG"].groupby("patient_id")[["p0", "p1", "p2", "target"]].mean()
        j = pre.join(post, lsuffix="_pre", rsuffix="_post", how="inner")
        j = j[j.target_pre >= 0]
        if j.empty:
            continue
        cp = j[["p0_pre", "p1_pre", "p2_pre"]].to_numpy().argmax(1)
        cq = j[["p0_post", "p1_post", "p2_post"]].to_numpy().argmax(1)
        y = j.target_pre.to_numpy().astype(int)
        n01, n10, p = mcnemar(cp == y, cq == y)
        rows.append(dict(model=m, n_patients=len(j), acc_pre=(cp == y).mean(), acc_post=(cq == y).mean(),
                         kappa_pre_post=kappa(cp, cq), mcnemar_pre_only=n01, mcnemar_post_only=n10, p_mcnemar=p))
    return pd.DataFrame(rows)


def robustness(pred, errors_csv, overlap_csv=None):
    """per model and mask; subset "all" scans and "clean" = patients whose OOF mask comes from a fold model that never
    saw any scan of the patient (brats_overlap.py; the honest RQ3 analysis)"""
    d = pred[pred.setting == "E6"]
    if d.empty:
        return pd.DataFrame()
    err = pd.read_csv(errors_csv) if Path(errors_csv).exists() else None
    clean = None
    if overlap_csv is not None and Path(overlap_csv).exists():
        ov = pd.read_csv(overlap_csv)
        if "clean" in ov:
            clean = set(ov.loc[ov.clean == "yes", "scan_id"])
    out = []
    for subset in (["all"] + (["clean"] if clean is not None else [])):
        dd = d if subset == "all" else d[d.scan_id.isin(clean)]
        r = _robustness(dd, err)
        if len(r):
            out.append(r.assign(subset=subset))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def _robustness(d, err):
    rows = []
    for m, g in d.groupby("model"):
        ex = seed_mean(g[g["mask"] == "expert"]).set_index("scan_id")
        for mask, h in g.groupby("mask"):
            a = seed_mean(h)
            r = dict(model=m, mask=mask, macro_auc=M.macro_auc(a), idh_auc=M.idh_auc(a), n=len(a))
            if mask != "expert":
                a = a.set_index("scan_id").join(ex[["p1", "p2"]], rsuffix="_ex", how="inner")
                a["dp"] = ((a.p1 + a.p2) - (a.p1_ex + a.p2_ex)).abs()
                r["mean_abs_dp_idh"] = a.dp.mean()
                if err is not None:
                    src = mask if mask in ("M1", "OOF") else f"M2:{mask[2:]}"
                    e = err[err.mask_source == src].set_index("scan_id")
                    a = a.join(e, how="left")
                    for t in ("false_ET", "missed_small_ET", "cavity_error"):
                        r[f"n_{t}"] = int(a[t].fillna(0).sum())
                        r[f"mean_abs_dp_idh_{t}"] = a.loc[a[t] == 1, "dp"].mean()
                        r[f"mean_abs_dp_idh_no_{t}"] = a.loc[a[t] == 0, "dp"].mean()
            rows.append(r)
    return pd.DataFrame(rows)


def main():
    P = paths()
    E = load_yaml("experiments.yaml")
    n_boot = int(E["statistics"]["bootstrap"])
    pred = load_predictions(P["work"]["predictions"])
    if pred.empty:
        raise SystemExit("no prediction files found")
    out = Path(P["work"]["tables"])
    out.mkdir(parents=True, exist_ok=True)
    main_table(pred, n_boot).to_csv(out / "main_results.csv", index=False)
    comparisons(pred, E, n_boot, P["work"]["predictions"]).to_csv(out / "comparisons.csv", index=False)
    paired(pred).to_csv(out / "paired_E3.csv", index=False)
    robustness(pred, out / "segmentation_errors.csv", Path(P["work"]["manifest"]).with_name("brats_overlap.csv")) \
        .to_csv(out / "robustness_E6.csv", index=False)
    print("tables written to", out)


if __name__ == "__main__":
    main()
