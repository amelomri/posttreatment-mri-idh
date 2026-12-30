"""Reports: REPORT_STAGE4.md, REPORT_GATE1.md, REPORT_GATE2.md (decisions exactly as frozen in configs/gate12.yaml and
the Gates 1-2 pre-registration). Predictions: pooled out-of-fold predictions of the five development folds; for a
deep variant, per examination the mean probability of IDH-mutant (p1 + p2) over its seeds (the decision), each seed
also reported. AUROC on the first post-treatment examination; agreement between the two examinations.

  python -m g12.evaluate stage4|gate1|gate2|all
"""
import argparse
import sys

import numpy as np
import pandas as pd

from . import inputs, stats as S
from .common import cfg, now, read_json, rh, run_dir
from .jobs import folds as all_folds, job_dir, seeds_of, train_id


def fmt(x, d=3):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{d}f}"


def fci(t, d=3):
    return f"{fmt(t[0], d)} ({fmt(t[1], d)} to {fmt(t[2], d)})"


def runtime_cost():
    p = run_dir() / "state.json"
    if not p.exists():
        return "runtime and cost: not available (no state.json)"
    s = read_json(p)
    if s.get("summary"):                            # merged reports (g12/merge.py): all instances together
        return "runtime and cost: " + s["summary"]
    return (f"instance {s.get('instance_type', '?')},{fmt(s.get('elapsed_hours'), 2)} h since launch, "
            f"cost so far about ${fmt(s.get('cost_usd'), 2)} at ${fmt(s.get('price_per_hour'), 2)}/h "
            f"(state of {s.get('updated', '?')})")


def audit_summary(prefix):
    rows = []
    for d in sorted((run_dir() / "jobs").glob(prefix + "*")):
        a = d / "audit.json"
        if a.exists():
            x = read_json(a)
            rows.append((d.name, x["violation"], len(x["train_patients"]), len(x["inner_val_patients"]),
                         len(x["outer_patients"])))
    n_bad = sum(r[1] for r in rows)
    return n_bad, rows


def job_status(variant, labels, folds, seeds):
    have = [(k, s) for k in folds for s in seeds if (job_dir(train_id(variant, labels, k, s)) / "DONE").exists()]
    return len(have), len(folds) * len(seeds)


def variant_preds(variant, labels="true", folds=None, seeds=None, require_all=True):
    """per examination: patient_id, scan_id, timepoint, fold, p (mean over seeds), p_s<seed> columns"""
    folds = all_folds() if folds is None else folds
    seeds = seeds_of(variant) if seeds is None else seeds
    frames = []
    for s in seeds:
        for k in folds:
            f = job_dir(train_id(variant, labels, k, s)) / "oof_predictions.csv"
            if not f.exists():
                if require_all:
                    return None
                continue
            d = pd.read_csv(f)
            d = d[d.visit.isin([1, 2])]            # PID0795's second identifier: training only
            frames.append(d.assign(seed=s, p=d.p1 + d.p2)[["patient_id", "scan_id", "visit", "fold", "seed", "p"]])
    if not frames:
        return None
    D = pd.concat(frames)
    W = D.pivot_table(index=["patient_id", "scan_id", "visit", "fold"], columns="seed", values="p").reset_index()
    sc = [c for c in W.columns if isinstance(c, (int, np.integer))]
    W = W.rename(columns={c: f"p_s{c}" for c in sc})
    W["p"] = W[[f"p_s{c}" for c in sc]].mean(1)
    return W


def first_last(W):
    """(visit 1 = the first post-treatment examination of Gate 0, visit 2 = the other examination of the same ALPTDG
    identifier), one row per patient each, in patient order"""
    a = W[W.visit == 1].sort_values("patient_id").reset_index(drop=True)
    b = W[W.visit == 2].sort_values("patient_id").reset_index(drop=True)
    return a, b


def true_y(pids):
    lab = inputs.labels("true")
    yb = inputs.idh_binary(lab)
    return np.array([yb[p] for p in pids])


# ------------------------------------------------------------------------------------------------ Stage 4
def stage4(write=True):
    C = cfg()["stage4"]
    lab = inputs.labels("shuffled", C["label_permutation_seed"])
    yb = inputs.idh_binary(lab)
    W = variant_preds(C["variant"], "shuffled", C["folds"], [C["seed"]])
    md = [f"# REPORT STAGE 4: masks and feasibility (shuffled labels)", "", f"written {now()}", ""]
    n_bad, rows = audit_summary(f"train__{C['variant']}__shuffled")
    if W is None:
        md += ["Stage 4 jobs not finished.", ""]
        ok = None
        a = (float("nan"),) * 3
    else:
        F, _ = first_last(W)
        y = np.array([yb[p] for p in F.patient_id])
        idx = S.boot_idx(y, cfg()["statistics"]["bootstrap"], cfg()["statistics"]["seed"])
        a = S.auc_ci(y, F.p.to_numpy(), idx)
        max_auc = rh("G12_STAGE4_MAX_AUC", float(C["max_auc"]))
        ok = bool(a[0] <= max_auc) and n_bad == 0 and len(rows) == len(C["folds"])
        md += [f"**Stage 4 check: {'PASSED' if ok else 'FAILED'}** (rule: pooled out-of-fold AUROC on shuffled labels "
               f"<= {C['max_auc']} and separation audit passed; {C['variant']}, folds {C['folds']}, seed {C['seed']}, "
               f"label permutation seed {C['label_permutation_seed']})", "",
               f"- AUROC (first examination, {len(F)} patients): {fci(a)}",
               f"- separation audit: {len(rows)} fits, {n_bad} violations", ""]
    md += ["## Runtime per fold (shuffled labels)", "", "| job | minutes | epochs | sec/epoch (mean) | GPU peak GB | best inner AUROC |",
           "|---|---|---|---|---|---|"]
    for k in C["folds"]:
        d = job_dir(train_id(C["variant"], "shuffled", k, C["seed"]))
        if (d / "metrics.json").exists():
            m = read_json(d / "metrics.json")
            lg = pd.read_csv(d / "log.csv")
            md.append(f"| {d.name} | {fmt(m['minutes'], 1)} | {m['epochs']} | {fmt(lg.sec.mean(), 1)} | "
                      f"{fmt(m['gpu_peak_gb'], 1)} | {fmt(m['best_inner_auc'])} |")
    md += ["", "## Automatic masks (phase 1 a)", ""] + masks_summary()
    est = run_dir() / "estimate.md"
    if est.exists():
        md += ["", "## Updated estimate", "", est.read_text()]
    md += ["", "## Runtime and cost", "", runtime_cost(), ""]
    if write:
        (run_dir() / "REPORT_STAGE4.md").write_text("\n".join(md))
    return ok


def masks_summary():
    q = sorted((run_dir() / "masks").glob("qc_*.csv"))
    if not q:
        return ["no mask QC yet"]
    Q = pd.concat([pd.read_csv(f) for f in q])
    done = sorted(p.name for p in (run_dir() / "masks").glob("DONE_*"))
    out = [f"- examinations with an automatic mask: {len(Q)} ({Q.patient_id.nunique()} patients); sources finished: "
           f"{', '.join(d[5:] for d in done) or 'none'}",
           f"- QC passed: {int(Q.qc_pass.sum())} of {len(Q)}; flagged: "
           f"{', '.join(Q[~Q.qc_pass].scan_id.tolist()) or 'none'}"]
    if "dice_whole_vs_expert" in Q:
        d = pd.to_numeric(Q.dice_whole_vs_expert, errors="coerce")
        out.append(f"- Dice of the whole lesion with the expert mask (descriptive): median {fmt(d.median())}, "
                   f"IQR {fmt(d.quantile(.25))} to {fmt(d.quantile(.75))}")
    return out


# ------------------------------------------------------------------------------------------------ Gate 1
def gate1(write=True):
    C, G = cfg(), cfg()["gate1"]
    B, seed = C["statistics"]["bootstrap"], C["statistics"]["seed"]
    O = inputs.gate0_oof().set_index("patient_id")
    md = ["# REPORT GATE 1: proposed region-token model vs radiomics plus age", "", f"written {now()}", "",
          "Proposed = arm A (random initialisation, expert masks, cross-entropy only, age input), 5 folds x 3 seeds, "
          "pooled out-of-fold predictions on the first post-treatment examination, mean probability over the seeds. "
          "Comparator fixed in advance: the nested radiomics plus age pipeline of Gate 0 (out-of-fold predictions "
          "reused). Paired patient-level bootstrap (2000, stratified by IDH) and DeLong.", ""]
    W = variant_preds(G["proposed"])
    if W is None:
        n, t = job_status(G["proposed"], "true", all_folds(), seeds_of(G["proposed"]))
        md += [f"Arm A not finished ({n} of {t} runs).", "", runtime_cost()]
        if write:
            (run_dir() / "REPORT_GATE1.md").write_text("\n".join(md))
        return None
    F, _ = first_last(W)
    pids = F.patient_id.tolist()
    y = true_y(pids)
    idx = S.boot_idx(y, B, seed)
    pa = F.p.to_numpy()
    comp = O.loc[pids, G["comparator"]].to_numpy()
    d = S.auc_diff_ci(y, pa, comp, idx)
    m = G["margin"]
    if d[1] > -m:
        dec = "CONTINUE"
    elif d[2] < 0 and d[1] <= -m:
        dec = "EVIDENCE OF DETERIORATION"
    else:
        dec = "INCONCLUSIVE"
    md += [f"**Gate 1 decision: {dec}.** AUROC difference (proposed minus {G['comparator']}) {fci(d)}; "
           f"rule: continue if the lower 95% CI bound > -{m}; deterioration if the upper bound < 0 and the lower bound "
           f"<= -{m}; otherwise inconclusive. The {m} margin is a PROVISIONAL RESOURCE-ALLOCATION MARGIN, not clinical "
           "non-inferiority." + ("" if dec == "CONTINUE" else " Not 'continue': review with the supervisors; RQ1 and "
                                 "RQ3 focus on the radiomics models."), "",
           f"Patients: {len(pids)} ({int(y.sum())} IDH-mutant / {int((1 - y).sum())} IDH-wildtype).", "",
           "## AUROCs and differences (proposed minus comparator)", "",
           "| model | AUROC (95% CI) | difference (95% CI) | DeLong p | role |", "|---|---|---|---|---|",
           f"| arm A (proposed; = imaging + age) | {fci(S.auc_ci(y, pa, idx))} | | | proposed |",
           f"| {G['comparator']} | {fci(S.auc_ci(y, comp, idx))} | {fci(d)} | {fmt(S.delong(y, pa, comp), 4)} | "
           "decision comparator |"]
    for c in G["additional_radiomics"]:
        pc = O.loc[pids, c].to_numpy()
        md.append(f"| {c} | {fci(S.auc_ci(y, pc, idx))} | {fci(S.auc_diff_ci(y, pa, pc, idx))} | "
                  f"{fmt(S.delong(y, pa, pc), 4)} | additional (not a decision criterion) |")
    for v in G["additional_deep"]:
        Wv = variant_preds(v)
        if Wv is None:
            n, t = job_status(v, "true", all_folds(), seeds_of(v))
            md.append(f"| {v} | pending ({n} of {t} runs) | | | additional |")
            continue
        pv = first_last(Wv)[0].set_index("patient_id").loc[pids, "p"].to_numpy()
        md.append(f"| {v} | {fci(S.auc_ci(y, pv, idx))} | {fci(S.auc_diff_ci(y, pa, pv, idx))} | "
                  f"{fmt(S.delong(y, pa, pv), 4)} | additional (not a decision criterion) |")
    md += ["", "## Per seed (arm A)", "", "| seed | AUROC (95% CI) | difference vs comparator (95% CI) |", "|---|---|---|"]
    for c in [c for c in F.columns if c.startswith("p_s")]:
        md.append(f"| {c[3:]} | {fci(S.auc_ci(y, F[c].to_numpy(), idx))} | {fci(S.auc_diff_ci(y, F[c].to_numpy(), comp, idx))} |")
    md += per_run_table(G["proposed"])
    n_bad, rows = audit_summary("train__")
    md += ["", "## Separation audit", "", f"{len(rows)} fits audited (training, inner validation and outer patient "
           f"sets), {n_bad} violations.", "", "## Runtime and cost", "", runtime_cost(), ""]
    if write:
        (run_dir() / "REPORT_GATE1.md").write_text("\n".join(md))
    return dec


def per_run_table(variant):
    md = ["", f"## Runs of {variant}", "", "| run | best epoch | best inner AUROC | outer-fold AUROC (first exam) | "
          "minutes | GPU peak GB |", "|---|---|---|---|---|---|"]
    for s in seeds_of(variant):
        for k in all_folds():
            d = job_dir(train_id(variant, "true", k, s))
            if (d / "metrics.json").exists():
                m = read_json(d / "metrics.json")
                md.append(f"| {d.name} | {m['best_epoch']} | {fmt(m['best_inner_auc'])} | "
                          f"{fmt(m['outer_first_exam_auc'])} | {fmt(m['minutes'], 1)} | {fmt(m['gpu_peak_gb'], 1)} |")
    return md


# ------------------------------------------------------------------------------------------------ Gate 2
def thresholds(variant, seeds):
    """per outer fold: Youden threshold on the inner-validation predictions (first examination, mean over seeds)"""
    lab = inputs.idh_binary(inputs.labels("true"))
    th = {}
    for k in all_folds():
        fr = []
        for s in seeds:
            f = job_dir(train_id(variant, "true", k, s)) / "inner_val_predictions.csv"
            if f.exists():
                d = pd.read_csv(f)
                fr.append(d.assign(p=d.p1 + d.p2, seed=s))
        if not fr:
            th[k] = 0.5
            continue
        D = pd.concat(fr)
        D = D[D.visit == 1].groupby(["patient_id", "scan_id"]).p.mean().reset_index()
        th[k] = S.youden([lab[p] for p in D.patient_id], D.p)
    return th


def agreement_table(variant, W):
    F, L = first_last(W)
    F, L = F.set_index("patient_id"), L.set_index("patient_id")
    pids = sorted(set(F.index) & set(L.index))
    seeds = [int(c[3:]) for c in W.columns if str(c).startswith("p_s")]
    th = thresholds(variant, seeds)
    t = np.array([th[int(F.loc[p, "fold"])] for p in pids])
    a, b = F.loc[pids, "p"].to_numpy(), L.loc[pids, "p"].to_numpy()
    return pids, a, b, t


def gate2(write=True):
    C, G = cfg(), cfg()["gate2"]
    B, seed = C["statistics"]["bootstrap"], C["statistics"]["seed"]
    md = ["# REPORT GATE 2: longitudinal training objectives (arms B and C vs arm A)", "", f"written {now()}", "",
          "Arms: A cross-entropy only; B = A + agreement of the two examinations; C = B + supervised contrastive loss "
          "on IDH; D patient-level InfoNCE (1 seed, descriptive). Same folds, epochs, batch size and seeds. Main "
          "agreement measure: ICC(2,1) of the predicted probabilities between the two post-treatment visits "
          "(out-of-fold, mean over seeds), 95% CI of the difference vs arm A; plus the AUROC difference (first "
          "examination). Paired patient-level bootstrap (2000, stratified by IDH).", ""]
    WA = variant_preds(G["reference"])
    if WA is None:
        md += ["Arm A not finished.", "", runtime_cost()]
        if write:
            (run_dir() / "REPORT_GATE2.md").write_text("\n".join(md))
        return None
    pids, a1, a2, tA = agreement_table(G["reference"], WA)
    y = true_y(pids)
    idx = S.boot_idx(y, B, seed)
    m = G["auc_margin"]
    rows, decs = [], {}
    ref = dict(icc=S.icc21(a1, a2), auc=S.auc(y, a1))
    for v in [G["reference"]] + G["arms"] + G["descriptive"]:
        W = WA if v == G["reference"] else variant_preds(v)
        if W is None:
            n, t = job_status(v, "true", all_folds(), seeds_of(v))
            rows.append(f"| {v} | pending ({n} of {t} runs) | | | | | | |")
            continue
        p_, b1, b2, tb = agreement_table(v, W)
        assert p_ == pids
        icc = S.ci([S.icc21(b1[i], b2[i]) for i in idx], S.icc21(b1, b2))
        au = S.auc_ci(y, b1, idx)
        mad = float(np.mean(np.abs(b1 - b2)))
        kap = S.kappa(b1 >= tb, b2 >= tb)
        if v == G["reference"]:
            rows.append(f"| {v} (reference) | {fci(au)} | {fci(icc)} | | | {fmt(mad)} | {fmt(kap)} | reference |")
            continue
        di = S.ci([S.icc21(b1[i], b2[i]) - S.icc21(a1[i], a2[i]) for i in idx], icc[0] - ref["icc"])
        da = S.auc_diff_ci(y, b1, a1, idx)
        if v in G["arms"]:
            if di[1] > 0 and da[1] > -m:
                dec = "EXTEND"
            elif di[2] < 0 or (da[2] < 0 and da[1] <= -m):
                dec = "EVIDENCE OF DETERIORATION"
            else:
                dec = "INCONCLUSIVE"
            decs[v] = dec
        else:
            dec = "descriptive (1 seed)"
        rows.append(f"| {v} | {fci(au)} | {fci(icc)} | {fci(di)} | {fci(da)} | {fmt(mad)} | {fmt(kap)} | {dec} |")
    md += ["**Gate 2 decisions:** " + ("; ".join(f"{k}: {v}" for k, v in decs.items()) or "pending") + ".", "",
           f"Rule: extend an arm if the ICC difference vs arm A has a 95% CI above 0 and the AUROC difference has a "
           f"lower 95% CI bound above -{m} (PROVISIONAL RESOURCE-ALLOCATION MARGIN); evidence of deterioration if the "
           f"ICC difference has an upper bound below 0, or the AUROC difference has an upper bound below 0 and a "
           f"lower bound at or below -{m}; otherwise inconclusive. Extra runs are follow-up experiments.", "",
           f"Patients with both examinations: {len(pids)} ({int(y.sum())} IDH-mutant).", "",
           "| arm | AUROC first exam (95% CI) | ICC(2,1) (95% CI) | ICC difference vs A (95% CI) | AUROC difference "
           "vs A (95% CI) | mean abs. difference | Cohen's kappa at the threshold | decision |",
           "|---|---|---|---|---|---|---|---|"] + rows
    md += ["", "Threshold for kappa: per outer fold, the Youden threshold of the inner-validation predictions of that "
           "fold (first examination, mean over seeds); no outer-fold label is used.", ""]
    for v in [G["reference"]] + G["arms"]:
        W = WA if v == G["reference"] else variant_preds(v)
        if W is None:
            continue
        md += ["", f"### Per seed: {v}", "", "| seed | AUROC | ICC(2,1) |", "|---|---|---|"]
        F, L = first_last(W)
        F, L = F.set_index("patient_id").loc[pids], L.set_index("patient_id").loc[pids]
        for c in [c for c in W.columns if str(c).startswith("p_s")]:
            md.append(f"| {c[3:]} | {fmt(S.auc(y, F[c]))} | {fmt(S.icc21(F[c], L[c]))} |")
    n_bad, r_ = audit_summary("train__")
    md += ["", "## Separation audit", "", f"{len(r_)} fits audited, {n_bad} violations.", "",
           "## Runtime and cost", "", runtime_cost(), ""]
    if write:
        (run_dir() / "REPORT_GATE2.md").write_text("\n".join(md))
    return decs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["stage4", "gate1", "gate2", "all"])
    a = ap.parse_args()
    r = {}
    if a.what in ("stage4", "all"):
        r["stage4"] = stage4()
    if a.what in ("gate1", "all"):
        r["gate1"] = gate1()
    if a.what in ("gate2", "all"):
        r["gate2"] = gate2()
    print(r)
    if a.what == "stage4" and r["stage4"] is not True:      # failed, or jobs missing: never a pass
        sys.exit(2)


if __name__ == "__main__":
    main()
