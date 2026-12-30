"""Analysis of the ablations A1, A2, A3 of arm A (AMENDMENT_ablation_20261228.md, section 4). Mac, CPU, saved
predictions only: no model, no inference, no fitting, no threshold chosen from the results. Development patients only,
patient-level out of fold. Additional exploratory analyses; the held-out and external cohorts are not used.

0. Reproduction first; STOPS on any difference:
   R1  REPORT_GATE1.md (Gates 1-2): arm A, radiomics + age (nested), imaging only and arm A per seed, recomputed from the
       Gates 1-2 out-of-fold files with the code used below for the ablations (Table S3 rows, other sign).
   R2  REPORT_AMEND_DEV.md section C (both mask sources) by the frozen amend_analyses.analysis_C, with the ablation
       predictions loaded as well (they must not change the frozen rows).
   R3  REVIEW_PREP_2.md development stability (imaging_only_stability.csv, per-fold rule) of arm A, imaging only and
       radiomics + age, recomputed with the same measures() (REVIEW_PREP_2.md section 3.3).
1. AUROC (phase 1): first post-treatment examination, out of fold, mean probability over seeds 0-2 (as Table S3);
   paired bootstrap 2,000 stratified by IDH, seed 2026, and DeLong; difference = model minus arm A. Also per seed
   (each seed's 5 fold models pooled) and per fit (fold x seed, point estimate on its outer fold).
2. Stability between expert and automatic masks (phase 2 deterministic passes), independent nnU-Net masks (189) and
   out-of-fold Stage 4 masks (94): mean |dp| (95% CI), median |dp|, median |dlogit|, crossings (corrections / new
   errors, McNemar), AUROC expert / automatic and its change; paired differences vs arm A (AUROC loss, mean |dp|).
   Thresholds: the frozen development rule (per outer fold, Youden of the other four folds, expert masks, visit 1;
   amend_analyses.thresholds), applied to the prediction set analysed. No frozen final threshold exists for the
   ablations: the final-threshold rows of REVIEW_PREP_2 are not repeated. Reported for the SEED MEAN (primary, as
   section 3.3) and for the INDIVIDUAL MODELS: per seed (5 fold models pooled, no averaging) and per fit.
   Side by side: arm A, imaging only, radiomics + age.
Keys D001-D189 (sorted development identifiers); no identifier is written.

  ~/venvs/gate0/bin/python -I -B analyse_ablation.py --out <dir> [--results ~/paper2_ablation_results/abl_20261228]
  --reproduce-only  step 0 only (works before the ablation results exist)
  --mock            self-test of the whole script: every "ablation" is a copy of arm A's files (outputs marked MOCK;
                    every ablation result must equal arm A's and every difference must be 0)
"""
import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup/scripts"))
import q3_imaging_only_stability as Q3  # noqa: E402  (REVIEW_PREP_2 measures; imports the frozen phaseb_lib + amend_analyses)

PL, AA, S = Q3.PL, Q3.AA, Q3.S
B, SEED = 2000, 2026
RAD = AA.RAD
MERGED = H / "paper2_gate12_results/MERGED"
REP1 = MERGED / "REPORT_GATE1.md"
BUNDLE = H / "paper2_ablation_bundle/inputs"
REVIEW_STAB = H / "paper2_radiogenomics/review_prep/followup/imaging_only_stability.csv"
ABL = {"abl1_no_region_tokens": "A1 no region tokens", "abl2_no_absent_token": "A2 no absent-region token",
       "abl3_tokens_no_transformer": "A3 region tokens, mean instead of Transformer"}
NAME = {"armA": "RT-Transformer + age (arm A)", **ABL, "imaging_only": "RT-Transformer, imaging only",
        RAD: "Radiomics + age (nested)"}
DEEP = ["armA", *ABL, "imaging_only"]
RULE = "development per-fold (frozen development rule)"
EPS = 1e-6
CHECKS, SOURCES = {}, {}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def src(p):
    SOURCES[str(p)] = sha(p)
    return p


def stop(msg):
    sys.exit(f"STOP: {msg}")


def logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


# ------------------------------------------------------------------------------------------- inputs
def merged_fits(v):
    return {(int(f.parent.name.split("__f")[1][0]), int(f.parent.name[-1])): f
            for f in sorted((MERGED / "jobs").glob(f"train__{v}__true__f*_s*/oof_predictions.csv"))}


def ablation_fits(root, mock):
    """{variant: {(fold, seed): oof file}} of the 45 fits (rehearsal folders excluded); mock: arm A's files"""
    if mock:
        return {v: merged_fits("armA") for v in ABL}
    F = {v: {} for v in ABL}
    for f in sorted(root.glob("*/runs/*/jobs/train__*__true__f*_s*/oof_predictions.csv")):
        if "__rehearsal_" in f.parents[2].name:
            continue
        v = f.parent.name.split("__")[1]
        if v not in ABL or not (f.parent / "DONE").exists():
            continue
        k, s = int(f.parent.name.split("__f")[1][0]), int(f.parent.name[-1])
        if (k, s) in F[v] and sha(F[v][(k, s)]) != sha(f):
            stop(f"two different copies of {f.parent.name}")
        F[v].setdefault((k, s), f)
    for v, d in F.items():
        if sorted(d) != [(k, s) for k in range(5) for s in range(3)]:
            stop(f"{v}: {len(d)} of the 15 fits found in {root}")
    return F


def ablation_passes(root, mock, tmp):
    """{scope: [detinf_predictions.csv of the 3 ablations]}; mock: arm A's pass c / d rows renamed"""
    out = {"eligible": [], "independent": []}
    for scope, frozen in (("eligible", Q3.DETC), ("independent", Q3.DETD)):
        for v in ABL:
            if mock:
                d = pd.read_csv(frozen / "detinf_predictions.csv")
                d = d[d.variant == "armA"].assign(variant=v)
                p = tmp / f"mock_{scope}_{v}.csv"
                d.to_csv(p, index=False)
                out[scope].append(p)
                continue
            fs = [f for f in root.glob(f"*/runs/*/jobs/post__detinf-{scope}-{v}/detinf_predictions.csv")
                  if "__rehearsal_" not in f.parents[2].name and (f.parent / "DONE").exists()]
            if len({sha(f) for f in fs}) != 1:
                stop(f"{scope} pass of {v}: {len(fs)} copies found (need one)")
            d = pd.read_csv(fs[0])
            fits = d.groupby(["seed", "fold"]).size()
            if len(fits) != 15 or set(d.variant) != {v}:
                stop(f"{scope} pass of {v}: {len(fits)} fits (need 15)")
            out[scope].append(src(fs[0]))
    return out


def oof_wide(files):
    """frozen g12.evaluate.variant_preds on a given set of files: per examination, p_s<seed> and p = their mean"""
    frames = []
    for (k, s), f in sorted(files.items(), key=lambda x: (x[0][1], x[0][0])):
        d = pd.read_csv(src(f))
        d = d[d.visit.isin([1, 2])]
        frames.append(d.assign(seed=s, p=d.p1 + d.p2)[["patient_id", "scan_id", "visit", "fold", "seed", "p"]])
    D = pd.concat(frames)
    W = D.pivot_table(index=["patient_id", "scan_id", "visit", "fold"], columns="seed", values="p").reset_index()
    sc = [c for c in W.columns if isinstance(c, (int, np.integer))]
    W = W.rename(columns={c: f"p_s{c}" for c in sc})
    W["p"] = W[[f"p_s{c}" for c in sc]].mean(1)
    return W[W.visit == 1].sort_values("patient_id").reset_index(drop=True)


# ------------------------------------------------------------------------------------------- 1. AUROC
def auroc_part(fits, md):
    L = pd.read_csv(src(BUNDLE / "labels_dev.csv"))
    yb = dict(zip(L.patient_id, L.idh_binary))
    O = pd.read_csv(src(BUNDLE / "gate0_oof_alptdg.csv")).set_index("patient_id")
    W = {"armA": oof_wide(merged_fits("armA")), "imaging_only": oof_wide(merged_fits("imaging_only"))}
    pids = W["armA"].patient_id.tolist()
    y = np.array([yb[p] for p in pids])
    idx = S.boot_idx(y, B, SEED)
    pa = W["armA"].p.to_numpy()
    comp = O.loc[pids, RAD].to_numpy()
    po = W["imaging_only"].set_index("patient_id").loc[pids, "p"].to_numpy()
    # R1: the Gates 1-2 report lines, regenerated
    rep = REP1.read_text().splitlines()
    src(REP1)
    want = [f"| arm A (proposed; = imaging + age) | {PL.fci(S.auc_ci(y, pa, idx))} | | | proposed |",
            f"| {RAD} | {PL.fci(S.auc_ci(y, comp, idx))} | {PL.fci(S.auc_diff_ci(y, pa, comp, idx))} | "
            f"{PL.f3(S.delong(y, pa, comp), 4)} | decision comparator |",
            f"| imaging_only | {PL.fci(S.auc_ci(y, po, idx))} | {PL.fci(S.auc_diff_ci(y, pa, po, idx))} | "
            f"{PL.f3(S.delong(y, pa, po), 4)} | additional (not a decision criterion) |"]
    want += [f"| {s} | {PL.fci(S.auc_ci(y, W['armA'][f'p_s{s}'].to_numpy(), idx))} | "
             f"{PL.fci(S.auc_diff_ci(y, W['armA'][f'p_s{s}'].to_numpy(), comp, idx))} |" for s in range(3)]
    miss = [w for w in want if w not in rep]
    CHECKS["R1_REPORT_GATE1_rows_reproduced"] = f"{len(want) - len(miss)} of {len(want)}"
    if miss:
        stop(f"REPORT_GATE1.md rows not reproduced: {miss}")
    if fits is None:
        return None
    for v, f in fits.items():
        W[v] = oof_wide(f)
        if W[v].patient_id.tolist() != pids:
            stop(f"{v}: first-examination patients differ from arm A's")
    rows, seeds, perfit = [], [], []
    md += ["## 1. Discrimination (phase 1, out of fold, first post-treatment examination, mean over seeds 0-2)", "",
           f"Patients: {len(pids)} ({int(y.sum())} IDH-mutant). Paired patient-level bootstrap ({B}, stratified by IDH, "
           f"seed {SEED}) and DeLong; difference = model minus arm A (Table S3 sign).", "",
           "| model | AUROC (95% CI) | difference vs arm A (95% CI) | DeLong p |", "|---|---|---|---|"]
    order = ["armA", *ABL, "imaging_only", RAD]
    for m in order:
        p = comp if m == RAD else W[m].set_index("patient_id").loc[pids, "p"].to_numpy()
        a = S.auc_ci(y, p, idx)
        d = S.auc_diff_ci(y, p, pa, idx) if m != "armA" else (np.nan,) * 3
        dl = S.delong(y, p, pa) if m != "armA" else np.nan
        rows.append(dict(model=m, model_name=NAME[m], n=len(pids), n_mut=int(y.sum()), auroc=PL.fci(a),
                         diff_vs_armA=PL.fci(d) if m != "armA" else "", delong_p=PL.f3(dl, 4) if m != "armA" else "",
                         auroc_est=a[0], diff_est=d[0]))
        md.append(f"| {NAME[m]} | {PL.fci(a)} | {PL.fci(d) if m != 'armA' else 'reference'} | "
                  f"{PL.f3(dl, 4) if m != 'armA' else ''} |")
    md += ["", "Individual models: AUROC per seed (the 5 fold models of one seed pooled; no averaging) and per fit "
           "(point estimate on the fit's own outer fold, about 38 patients).", "",
           "| model | seed 0 (95% CI) | seed 1 (95% CI) | seed 2 (95% CI) | 15 fits: median (min to max) |",
           "|---|---|---|---|---|"]
    for m in DEEP:
        Wm = W[m].set_index("patient_id").loc[pids]
        cells = []
        for s in range(3):
            a = S.auc_ci(y, Wm[f"p_s{s}"].to_numpy(), idx)
            seeds.append(dict(model=m, seed=s, auroc=PL.fci(a), auroc_est=a[0]))
            cells.append(PL.fci(a))
        fa = []
        for k in range(5):
            sel = (Wm.fold == k).to_numpy()
            for s in range(3):
                v = S.auc(y[sel], Wm[f"p_s{s}"].to_numpy()[sel])
                fa.append(v)
                perfit.append(dict(model=m, fold=k, seed=s, n=int(sel.sum()), n_mut=int(y[sel].sum()), auroc=v))
        md.append(f"| {NAME[m]} | {' | '.join(cells)} | {np.median(fa):.3f} ({min(fa):.3f} to {max(fa):.3f}) |")
    md.append("")
    return pd.DataFrame(rows), pd.DataFrame(seeds), pd.DataFrame(perfit)


# ------------------------------------------------------------------------------------------- 2. stability
def load_P(passes, per_seed, tmp):
    def files(lst, tag):
        if not per_seed:
            return [str(src(f)) for f in lst]
        out = []
        for n, f in enumerate(lst):
            d = pd.read_csv(src(f))
            d["variant"] = d.variant + "|s" + d.seed.astype(str)
            p = tmp / f"{tag}_{n}.csv"
            d.to_csv(p, index=False)
            out.append(str(p))
        return out
    a = argparse.Namespace(deep=files([Q3.DETC / "detinf_predictions.csv"] + passes["eligible"], "c"),
                           deep_indep=files([Q3.DETD / "detinf_predictions.csv"] + passes["independent"], "d"),
                           rad=[str(src(Q3.RADC)), str(src(Q3.RADD))],
                           errors=[str(src(Q3.DETC / "detinf_errors.csv")), str(src(Q3.DETD / "detinf_errors.csv"))],
                           shuffled_labels=None)
    AA.XCHECK.clear()
    P, _, y = AA.load(a)
    return P, y, dict(AA.XCHECK)


def pairs(P, y, m, srcname):
    X = AA.wide(P, m, 1, y, AA.thresholds(P, m, y))
    ek = "expert_indep_pass" if srcname == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
    e = X[X.condition == ek].set_index("patient_id")
    u = X[X.condition == srcname].set_index("patient_id")
    pid = sorted(set(e.index) & set(u.index))
    yy = np.array([y[p] for p in pid])
    pe, pa = e.loc[pid, "p"].to_numpy(), u.loc[pid, "p"].to_numpy()
    thr = AA.thresholds(P, m, y)
    fold = e.loc[pid, "fold"].astype(int).to_numpy()
    tv = np.array([thr[f] for f in fold])
    if not (e.loc[pid, "cls"].to_numpy() == (pe >= tv).astype(int)).all():
        stop(f"{m}: per-fold classes differ from the frozen rule")
    return pid, yy, pe, pa, tv, fold


def stability(P, y, models, key, ref="armA"):
    summ, per, keep = [], [], {}
    for sname in ("indep", "auto"):
        for m in models:
            pid, yy, pe, pa, tv, fold = pairs(P, y, m, sname)
            Q3.NAME.setdefault(m, NAME.get(m.split("|")[0], m) + (f", seed {m.split('|s')[1]}" if "|s" in m else ""))
            pr, s, _ = Q3.measures(pid, yy, pe, pa, tv, key, "development", sname, RULE, m)
            keep[(sname, m)] = (pid, yy, pe, pa, tv, fold)
            summ.append(s)
            per.append(pr)
        for s in summ:
            if s["mask_source"] != sname:
                continue
            m = s["model"]
            pid, yy, pe, pa = keep[(sname, m)][:4]
            if ref and m != ref and (sname, ref) in keep:
                s["auroc_loss_minus_armA"], s["mean_abs_dp_minus_armA"] = Q3.paired(
                    *[keep[(sname, ref)][j] for j in (0, 2, 3)], pid, yy, pe, pa)
            if (sname, RAD) in keep and m != RAD:
                pr_, yr, rer, rar = keep[(sname, RAD)][:4]
                s["auroc_loss_radiomics_minus_model"], s["mean_abs_dp_radiomics_minus_model"] = Q3.paired(
                    pid, pe, pa, pr_, yr, rer, rar)
    return summ, per, keep


def per_fit_rows(keep):
    rows = []
    for (sname, m), (pid, yy, pe, pa, tv, fold) in keep.items():
        if "|s" not in m:
            continue
        for k in range(5):
            i = fold == k
            ce, ca = pe[i] >= tv[i], pa[i] >= tv[i]
            cr = ce != ca
            co = cr & (ca == yy[i].astype(bool))
            d = np.abs(pa[i] - pe[i])
            rows.append(dict(mask_source=sname, model=m.split("|")[0], seed=int(m.split("|s")[1]), fold=k, n=int(i.sum()),
                             n_mut=int(yy[i].sum()), threshold=float(tv[i][0]), mean_abs_dp=d.mean(),
                             median_abs_dp=float(np.median(d)), median_abs_dlogit=float(np.median(np.abs(logit(pa[i]) - logit(pe[i])))),
                             crossings=int(cr.sum()), corrections=int(co.sum()), new_errors=int((cr & ~co).sum()),
                             auroc_expert=S.auc(yy[i], pe[i]), auroc_auto=S.auc(yy[i], pa[i])))
    return pd.DataFrame(rows)


def stability_part(passes, tmp, md, have_ablations):
    rep = Q3.REPD.read_text().splitlines()
    src(Q3.REPD)
    P, y, xc = load_P(passes, False, tmp)
    yd = {p: int(v) for p, v in y.items() if v in (0, 1)}
    key = {p: f"D{i + 1:03d}" for i, p in enumerate(sorted(yd))}
    # R2: frozen section C rows, with the ablation predictions loaded too
    md_frozen = AA.analysis_C(P, y, ["auto", "indep"])
    for sname, hdr in (("auto", "### Mask source: eligible fold (Stage 4)"), ("indep", "### Mask source: independent model")):
        if Q3.block(md_frozen, hdr) != Q3.block(rep, hdr):
            stop(f"REPORT_AMEND_DEV.md section C not reproduced ({sname})")
    CHECKS["R2_REPORT_AMEND_DEV_section_C_reproduced"] = True
    CHECKS["passes_c_d_expert_crosscheck_all_models"] = xc
    models = ["armA", *(ABL if have_ablations else []), "imaging_only", RAD]
    summ, per, _ = stability(P, y, models, key)
    # R3: REVIEW_PREP_2 development rows (per-fold rule)
    R = pd.read_csv(src(REVIEW_STAB), dtype=str)
    R = R[(R.cohort == "development") & (R.threshold_rule == RULE)]
    cols = ["n", "n_mut", "auroc_expert", "auroc_auto", "auroc_diff", "delong_p", "mean_abs_dp_ci", "crossings",
            "corrections", "new_errors", "mcnemar_p", "auroc_loss_minus_armA", "mean_abs_dp_minus_armA",
            "auroc_loss_radiomics_minus_model", "mean_abs_dp_radiomics_minus_model"]
    bad = []
    for s in summ:
        if s["model"] not in ("armA", "imaging_only", RAD):
            continue
        r = R[(R.model == s["model"]) & (R.mask_source == s["mask_source"])]
        if len(r) != 1:
            bad.append((s["model"], s["mask_source"], "row missing"))
            continue
        r = r.iloc[0]
        for c in cols:
            a, b = str(s.get(c, "")), "" if pd.isna(r[c]) else str(r[c])
            if c in ("n", "n_mut", "crossings", "corrections", "new_errors"):
                a, b = str(int(float(a))), str(int(float(b)))
            if s["model"] == "imaging_only" and c in ("auroc_loss_minus_armA", "mean_abs_dp_minus_armA") and not b:
                continue
            if a != b and not (c in ("auroc_loss_minus_armA", "mean_abs_dp_minus_armA") and not a and not b):
                bad.append((s["model"], s["mask_source"], c, a, b))
        for c in ("abs_dp_median", "abs_dlogit_median", "abs_dp_mean", "abs_dlogit_mean"):
            if abs(float(s[c]) - float(r[c])) > 1e-6:
                bad.append((s["model"], s["mask_source"], c, s[c], r[c]))
    CHECKS["R3_REVIEW_PREP_2_development_rows_reproduced"] = not bad
    if bad:
        stop(f"REVIEW_PREP_2 development stability rows not reproduced: {bad[:6]}")
    if not have_ablations:
        return None
    # individual models: per seed (5 fold models pooled), per fit
    Ps, ys, _ = load_P(passes, True, tmp)
    summ_s, per_s, keep_s = [], [], {}
    for s in range(3):
        a, b, k = stability(Ps, ys, [f"{m}|s{s}" for m in DEEP], key, ref=None)
        summ_s += a
        per_s += b
        keep_s.update(k)
    PF = per_fit_rows(keep_s)
    # cross-check of each ablation's two passes (expert condition), and the floor of each pass
    xab = []
    for i, v in enumerate(ABL):
        c = pd.read_csv(passes["eligible"][i])
        d = pd.read_csv(passes["independent"][i])
        m = c[c.condition == "expert"].merge(d[d.condition == "expert"], on=["base_scan", "seed"], suffixes=("_c", "_d"))
        xab.append(dict(model=v, n=len(m), max_abs_diff=float((m.p_mut_c - m.p_mut_d).abs().max()),
                        bit_identical=bool((m.p_mut_c == m.p_mut_d).all())))
    CHECKS["ablation_passes_expert_crosscheck"] = xab
    # ---- report
    S1 = pd.DataFrame(summ)
    md += ["## 2. Stability between expert and automatic masks (phase 2, development, first examination)", "",
           "Deterministic re-inference (fp32, batch 1) of every fit; expert vs automatic masks of the same pass. "
           f"Thresholds: {RULE}. Paired differences: other minus arm A, common patients, paired bootstrap ({B}, seed "
           f"{SEED}). Passes c/d expert cross-check (all models): {xc}.", ""]
    for sname, title in (("indep", "independent nnU-Net masks (all development patients)"),
                         ("auto", "out-of-fold Stage 4 masks (segmentation-eligible patients)")):
        T = S1[S1.mask_source == sname]
        md += [f"### Seed mean, {title}", "",
               "| model | patients (IDH-mut) | AUROC expert | AUROC automatic | AUROC change (95% CI) | mean abs dp (95% CI) | "
               "median abs dp | median abs dlogit | crossings (corrections / new errors) | AUROC loss vs arm A (95% CI) | "
               "mean abs dp vs arm A (95% CI) |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in T.itertuples():
            md.append(f"| {NAME[r.model]} | {r.n} ({r.n_mut}) | {r.auroc_expert} | {r.auroc_auto} | {r.auroc_diff} | "
                      f"{r.mean_abs_dp_ci} | {r.abs_dp_median:.4f} | {r.abs_dlogit_median:.4f} | {r.crossings} "
                      f"({r.corrections} / {r.new_errors}) | {getattr(r, 'auroc_loss_minus_armA', '') if r.model != 'armA' else 'reference'} | "
                      f"{getattr(r, 'mean_abs_dp_minus_armA', '') if r.model != 'armA' else 'reference'} |")
        S2 = pd.DataFrame([x for x in summ_s if x["mask_source"] == sname])
        md += ["", f"Individual models, {title}: per seed (5 fold models pooled, single-model predictions) and over "
               "the 15 fits (each on its own outer fold).", "",
               "| model | seed | mean abs dp (95% CI) | median abs dlogit | crossings (corrections / new errors) | "
               "AUROC change (95% CI) |", "|---|---|---|---|---|---|"]
        for r in S2.itertuples():
            md.append(f"| {NAME[r.model.split('|')[0]]} | {r.model.split('|s')[1]} | {r.mean_abs_dp_ci} | "
                      f"{r.abs_dlogit_median:.4f} | {r.crossings} ({r.corrections} / {r.new_errors}) | {r.auroc_diff} |")
        F = PF[PF.mask_source == sname]
        md += ["", "| model | 15 fits: mean abs dp, median (min to max) | median abs dlogit, median (min to max) | "
               "crossings, total (corrections / new errors) | fits with any crossing |", "|---|---|---|---|---|"]
        for m in DEEP:
            g = F[F.model == m]
            md.append(f"| {NAME[m]} | {g.mean_abs_dp.median():.4f} ({g.mean_abs_dp.min():.4f} to {g.mean_abs_dp.max():.4f}) | "
                      f"{g.median_abs_dlogit.median():.4f} ({g.median_abs_dlogit.min():.4f} to {g.median_abs_dlogit.max():.4f}) | "
                      f"{g.crossings.sum()} ({g.corrections.sum()} / {g.new_errors.sum()}) | {int((g.crossings > 0).sum())} of {len(g)} |")
        md.append("")
    return S1, pd.DataFrame(summ_s), PF, pd.concat(per + per_s, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--results", default=str(H / "paper2_ablation_results/abl_20261228"))
    ap.add_argument("--reproduce-only", action="store_true")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="abl_analysis_"))
    t0 = time.time()
    root = Path(a.results)
    tag = "MOCK SELF-TEST (every 'ablation' = a copy of arm A; NOT RESULTS)" if a.mock else ""
    md = [f"# Ablations A1, A2, A3 of arm A: development analysis{' - ' + tag if tag else ''}", "",
          f"Written {time.strftime('%F %T')}. Additional exploratory analyses (AMENDMENT_ablation_20261228.md); "
          "development patients only, patient-level out of fold, same folds, inner-validation patients and seeds as "
          "Gates 1-2; the held-out and external cohorts are not used.", ""]
    lk = BUNDLE / "ablation_lock.json"
    if lk.exists():
        L = json.loads(lk.read_text())
        md += [f"Frozen amendment SHA-256 {L['prereg_sha256']}; code {L['code_sha256']} (ablation_lock.json).", ""]
    have = not a.reproduce_only
    fits = ablation_fits(root, a.mock) if have else None
    passes = ablation_passes(root, a.mock, tmp) if have else {"eligible": [], "independent": []}
    body = []
    A1 = auroc_part(fits, body)
    A2 = stability_part(passes, tmp, body, have)
    md += ["## 0. Reproduction checks (passed; the script stops otherwise)", ""] + \
          [f"- {k}: {v}" for k, v in CHECKS.items()] + [""] + body
    if have:
        A1[0].to_csv(out / "auroc_seed_mean.csv", index=False)
        A1[1].to_csv(out / "auroc_per_seed.csv", index=False)
        A1[2].to_csv(out / "auroc_per_fit.csv", index=False, float_format="%.6f")
        A2[0].to_csv(out / "stability_seed_mean.csv", index=False, float_format="%.6f")
        A2[1].to_csv(out / "stability_per_seed.csv", index=False, float_format="%.6f")
        A2[2].to_csv(out / "stability_per_fit.csv", index=False, float_format="%.6f")
        A2[3].sort_values(["mask_source", "model", "key"]).to_csv(out / "stability_per_patient.csv", index=False,
                                                                  float_format="%.6f")
        if a.mock:                         # self-test: every ablation must equal arm A
            R = A1[0].set_index("model")
            S1 = A2[0].set_index(["mask_source", "model"])
            ok = all(abs(R.loc[v, "diff_est"]) < 1e-12 and R.loc[v, "auroc"] == R.loc["armA", "auroc"] for v in ABL)
            for sname in ("indep", "auto"):
                for v in ABL:
                    ok &= S1.loc[(sname, v), "mean_abs_dp_ci"] == S1.loc[(sname, "armA"), "mean_abs_dp_ci"]
                    ok &= str(S1.loc[(sname, v), "mean_abs_dp_minus_armA"]).startswith("0.000 (0.000 to 0.000)")
                    ok &= S1.loc[(sname, v), "crossings"] == S1.loc[(sname, "armA"), "crossings"]
            PF = A2[2]
            for v in ABL:
                g, r = PF[PF.model == v].reset_index(drop=True), PF[PF.model == "armA"].reset_index(drop=True)
                ok &= np.allclose(g.mean_abs_dp, r.mean_abs_dp) and (g.crossings == r.crossings).all()
            CHECKS["MOCK_self_test_ablations_equal_armA"] = bool(ok)
            md.insert(2, f"**MOCK SELF-TEST {'PASSED' if ok else 'FAILED'}: every ablation result equals arm A's, "
                         "every difference is 0.**\n")
            if not ok:
                (out / "ABLATION_ANALYSIS.md").write_text("\n".join(md) + "\n")
                stop("mock self-test failed")
    md += ["## Inputs (SHA-256)", ""] + [f"- {sha_}  {p.replace(str(H), '~')}" for p, sha_ in sorted(SOURCES.items())
                                          if not p.startswith(str(tmp))] + \
          ["", f"Run time {time.time() - t0:.0f} s.", ""]
    (out / "ABLATION_ANALYSIS.md").write_text("\n".join(md))
    (out / "checks.json").write_text(json.dumps(dict(checks=CHECKS, sources=SOURCES), indent=1, default=str))
    with open(out / "SHA256SUMS", "w") as f:
        for p in sorted(out.iterdir()):
            if p.is_file() and p.name != "SHA256SUMS":
                f.write(f"{sha(p)}  {p.name}\n")
    print(json.dumps(CHECKS, indent=1, default=str))
    print(f"written {out} ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
