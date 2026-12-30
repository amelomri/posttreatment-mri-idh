"""POST HOC, descriptive (review preparation, follow-up of 28 Dec 2026), Q3: stability of the imaging-only
RT-Transformer under automatic masks, next to RT-Transformer + age and radiomics + age. Saved predictions only; no
model, no inference, no fitting; no threshold or model is chosen from it.

Held-out UCSF-ALPTDG (46) and UCSD-PTGBM (122), pooled 168: final predictions (15-model ensembles), visit 1, expert vs
independent nnU-Net masks (main table) and expert vs out-of-fold Stage 4 masks (secondary), frozen thresholds.
The frozen Phase B function phaseb_lib.section_C is called as it is, with "imaging_only" added to its model list.
Check first: its rows for the five Table 3 models equal REPORT_FINAL.md section 11 (main analysis) line by line, and
the Table 3 cells (mean |dp| to 3 decimals, corrections, new errors) are reproduced. Stops otherwise.

Development (out of fold, mean over the 3 seed models per examination, as amend_analyses.load): pass d (expert vs
independent masks, 189 patients) and pass c (expert vs out-of-fold masks, 94 patients); radiomics + age and volumes +
age from the development radiomics files read by the frozen report. Thresholds: (a) the frozen development rule
(per outer fold, Youden of the other four folds; amend_analyses.thresholds), which reproduces REPORT_AMEND_DEV.md
section C; (b) the frozen final thresholds (final_thresholds_deterministic.json). Check first: the rows for the five
reported models equal REPORT_AMEND_DEV.md section C line by line. Stops otherwise.

Measures: mean |dp| (95% CI) and median, IQR, P90, max of |dp| and |dlogit| (p clipped to [1e-6, 1 - 1e-6]); AUROC
expert / automatic; crossings, corrections, new errors, exact McNemar p; paired differences in mean |dp| and in AUROC
loss (other minus RT-Transformer + age, and radiomics + age minus imaging-only), paired bootstrap 2,000, seed 2026;
distance of the expert prediction from the threshold.
Keys: D001-D189 (development, sorted identifiers), H.. and U... as REVIEW_PREP.md. No identifier is written.
Run: ~/venvs/gate0/bin/python -I -B q3_imaging_only_stability.py <out_dir>
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
for p in (H / "paper2_radiogenomics/lambda_final/mac", H / "paper2_radiogenomics/lambda_amend/mac"):
    sys.path.insert(0, str(p))
import phaseb_lib as PL  # noqa: E402  (frozen Phase B library, read-only)
import amend_analyses as AA  # noqa: E402  (frozen development analysis, read-only)

S = PL.S
B, SEED = PL.B, PL.SEED
RAD, VOL = PL.RAD, PL.VOL
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
REPF = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/REPORT_FINAL.md"
THRF = H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json"
SPLIT = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split/v2/patients.csv"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
DETC = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf"
DETD = H / "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf"
RADC = H / "paper2_stage6_results/FINAL/rq3_radiomics_predictions.csv"
RADD = H / "paper2_amend_results/FINAL/rq3_radiomics_predictions_indep.csv"
REPD = H / "paper2_amend_results/FINAL/REPORT_AMEND_DEV.md"
LABDEV = H / "paper2_amend_bundle/inputs/labels_dev.csv"
CODE = [H / "paper2_radiogenomics/lambda_final/mac/phaseb_lib.py", H / "paper2_radiogenomics/lambda_amend/mac/amend_analyses.py",
        H / "paper2_radiogenomics/lambda_amend/g12/stats.py"]
SEC_C = ["armA", RAD, VOL, "armC", "robust"]
ALL = SEC_C + ["imaging_only"]
NAME = {"armA": "RT-Transformer + age", RAD: "Radiomics + age (nested)", VOL: "Volumes + age",
        "armC": "RT-Transformer + SupCon", "robust": "Segmentation-robust", "imaging_only": "RT-Transformer, imaging only"}
TABLE3 = {("armA", "heldout"): (0.029, 2, 0), ("armA", "ucsd"): (0.036, 1, 2), ("armA", "pooled"): (0.034, 3, 2),
          (RAD, "heldout"): (0.100, 1, 4), (RAD, "ucsd"): (0.156, 17, 10), (RAD, "pooled"): (0.140, 18, 14),
          (VOL, "heldout"): (0.066, 2, 0), (VOL, "ucsd"): (0.067, 3, 3), (VOL, "pooled"): (0.067, 5, 3),
          ("armC", "heldout"): (0.032, 0, 0), ("armC", "ucsd"): (0.035, 1, 3), ("armC", "pooled"): (0.035, 1, 3),
          ("robust", "heldout"): (0.022, 0, 0), ("robust", "ucsd"): (0.033, 0, 1), ("robust", "pooled"): (0.030, 0, 1)}
EPS = 1e-6
MAIN = "main (QC-failed masks excluded, addendum item 1)"
COH = {"heldout": "held-out UCSF-ALPTDG", "ucsd": "UCSD-PTGBM", "pooled": "pooled (secondary)"}
SRCN = {"indep": "independent model", "auto": "eligible-fold model"}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def q(x):
    x = np.asarray(x, float)
    return dict(mean=x.mean(), median=np.median(x), q1=np.quantile(x, .25), q3=np.quantile(x, .75),
                p90=np.quantile(x, .9), max=x.max())


def block(md_lines, header):
    """table rows that follow a header line in a markdown report, until the next header"""
    out, on = [], False
    for ln in md_lines:
        if ln.startswith("#"):
            on = ln.strip() == header.strip()
            continue
        if on and ln.startswith("| ") and not ln.startswith("| model") and not ln.startswith("|---"):
            out.append(ln.rstrip())
    return out


def paired(pid_a, ae, aa, pid_m, ye, me, ma):
    """frozen between-model rule (section_C): other minus reference, common patients, paired bootstrap"""
    A = dict(zip(pid_a, zip(ae, aa)))
    com = [i for i, p in enumerate(pid_m) if p in A]
    yy2 = ye[com]
    a_e = np.array([A[pid_m[i]][0] for i in com])
    a_a = np.array([A[pid_m[i]][1] for i in com])
    m_e, m_a = me[com], ma[com]
    idx = S.boot_idx(yy2, B, SEED)
    loss = lambda i: (S.auc(yy2[i], m_e[i]) - S.auc(yy2[i], m_a[i])) - (S.auc(yy2[i], a_e[i]) - S.auc(yy2[i], a_a[i]))  # noqa: E731
    dd = lambda i: np.abs(m_a[i] - m_e[i]).mean() - np.abs(a_a[i] - a_e[i]).mean()  # noqa: E731
    allr = np.arange(len(yy2))
    return PL.fci(S.ci([loss(i) for i in idx], loss(allr))), PL.fci(S.ci([dd(i) for i in idx], dd(allr)))


def measures(pid, yy, pe, pa, thr_vec, key, cohort, src, rule, m):
    """per-patient rows and one summary row"""
    ce, ca = (pe >= thr_vec).astype(int), (pa >= thr_vec).astype(int)
    cr = ce != ca
    co = cr & (ca == yy)
    dlg = np.abs(logit(pa) - logit(pe))
    dist_p, dist_l = np.abs(pe - thr_vec), np.abs(logit(pe) - logit(thr_vec))
    per = pd.DataFrame(dict(key=[key[p] for p in pid], cohort=cohort, mask_source=src, threshold_rule=rule, model=m,
                            idh_mutant=yy, threshold=thr_vec, p_expert=pe, p_auto=pa, abs_dp=np.abs(pa - pe),
                            abs_dlogit=dlg, dist_thr_p=dist_p, dist_thr_logit=dist_l, class_expert=ce, class_auto=ca,
                            crossing_type=np.where(~cr, "", np.where(co, "correction", "new error"))))
    idx = S.boot_idx(yy, B, SEED)
    d = np.abs(pa - pe)
    s = dict(cohort=cohort, mask_source=src, threshold_rule=rule, model=m, model_name=NAME[m], n=len(pid),
             n_mut=int(yy.sum()), auroc_expert=PL.fci(S.auc_ci(yy, pe, idx)), auroc_auto=PL.fci(S.auc_ci(yy, pa, idx)),
             auroc_diff=PL.fci(S.auc_diff_ci(yy, pa, pe, idx)), delong_p=PL.f3(S.delong(yy, pa, pe), 4),
             mean_abs_dp_ci=PL.fci(S.ci([d[i].mean() for i in idx], d.mean())),
             **{f"abs_dp_{k}": v for k, v in q(d).items()}, **{f"abs_dlogit_{k}": v for k, v in q(dlg).items()},
             crossings=int(cr.sum()), corrections=int(co.sum()), new_errors=int((cr & ~co).sum()),
             mcnemar_p=PL.f3(PL.mcnemar_exact(int(co.sum()), int((cr & ~co).sum())), 4))
    t = dict(cohort=cohort, mask_source=src, threshold_rule=rule, model=m, model_name=NAME[m], n=len(pid),
             threshold=("per outer fold" if len(set(np.round(thr_vec, 12))) > 1 else f"{thr_vec[0]:.4f}"),
             **{f"dist_p_{k}": v for k, v in q(dist_p).items() if k in ("median", "q1", "q3")},
             **{f"dist_logit_{k}": v for k, v in q(dist_l).items() if k in ("median", "q1", "q3")},
             within_0_05=int((dist_p <= 0.05).sum()), within_0_10=int((dist_p <= 0.10).sum()), crossers=int(cr.sum()),
             crossers_dist_p_median=float(np.median(dist_p[cr])) if cr.any() else np.nan,
             crossers_dist_p_max=float(dist_p[cr].max()) if cr.any() else np.nan,
             crossers_abs_dp_median=float(np.median(d[cr])) if cr.any() else np.nan)
    return per, s, t


def final_part(checks):
    thr_all = json.loads(THRF.read_text())["thresholds"]
    thr = {m: float(thr_all[m]["threshold"]) for m in ALL}
    pat = pd.read_csv(SPLIT, usecols=["patient_id", "idh", "split"])
    hel = pat[(pat.split == "heldout") & pat.idh.isin(["mutant", "wildtype"])]
    excl = re.findall(r'U\.patient_id != "([^"]+)"', PHASEB.read_text())
    U = pd.read_csv(APPB, usecols=["patient_id", "idh", "idh_src"])
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    yh = {p: int(i == "mutant") for p, i in zip(hel.patient_id, hel.idh)}
    yu = {p: int(i == "mutant") for p, i in zip(U.patient_id, U.idh)}
    key = {p: f"H{i + 1:02d}" for i, p in enumerate(sorted(yh))}
    key.update({p: f"U{i + 1:03d}" for i, p in enumerate(sorted(yu))})
    y = {**yh, **yu}
    P = pd.read_csv(PRED)
    P = P[(P.visit == 1) & P.model.isin(ALL)]
    sets = {"heldout": P[P.set == "alptdg_heldout"], "ucsd": P[(P.set == "ucsd") & P.patient_id.isin(yu)],
            "pooled": P[(P.set == "alptdg_heldout") | ((P.set == "ucsd") & P.patient_id.isin(yu))]}
    rep = REPF.read_text().splitlines()
    per_all, summ, dist = [], [], []
    mism = []
    for coh, Pc in sets.items():
        for src in ("indep", "auto"):
            title = f"{COH[coh]}, {MAIN}"
            md, keep = PL.section_C(Pc, y, thr, [src], ALL, title, min_patients=3)
            header = f"### {title}: {SRCN[src]} masks"
            want = block(rep, header)
            got = [ln.rstrip() for ln in md if ln.startswith("| ") and not ln.startswith("| model")
                   and not ln.startswith("|---") and not ln.startswith("| imaging-only")]
            if got != want:
                mism.append((coh, src, [g for g in got if g not in want][:2], [w for w in want if w not in got][:2]))
            k = keep[src]
            for m in ALL:
                pid, yy, pe, pa = k[m]
                per, s, t = measures(pid, yy, pe, pa, np.full(len(pid), thr[m]), key, coh, src, "frozen final", m)
                if m != "armA":
                    s["auroc_loss_minus_armA"], s["mean_abs_dp_minus_armA"] = paired(*[k["armA"][j] for j in (0, 2, 3)],
                                                                                    pid, yy, pe, pa)
                if m != RAD:
                    pr, yr, rer, rar = k[RAD]
                    s["auroc_loss_radiomics_minus_model"], s["mean_abs_dp_radiomics_minus_model"] = paired(
                        pid, pe, pa, pr, yr, rer, rar)
                per_all.append(per)
                summ.append(s)
                dist.append(t)
                if src == "indep" and (m, coh) in TABLE3:
                    got3 = (round(float(np.abs(pa - pe).mean()) + 1e-12, 3), s["corrections"], s["new_errors"])
                    if got3 != TABLE3[(m, coh)]:
                        mism.append(("table3", m, coh, got3, TABLE3[(m, coh)]))
    checks["final_section_C_rows_equal_REPORT_FINAL_and_table3_cells"] = not mism
    if mism:
        sys.exit(f"STOP: frozen rows not reproduced: {mism}")
    return per_all, summ, dist, y, key


def dev_part(checks):
    a = argparse.Namespace(deep=[str(DETC / "detinf_predictions.csv")], deep_indep=[str(DETD / "detinf_predictions.csv")],
                           rad=[str(RADC), str(RADD)], errors=[str(DETC / "detinf_errors.csv"), str(DETD / "detinf_errors.csv")],
                           shuffled_labels=None)
    P, _, y = AA.load(a)
    checks["development_pass_crosscheck"] = dict(AA.XCHECK)
    yd = {p: int(v) for p, v in y.items() if v in (0, 1)}
    key = {p: f"D{i + 1:03d}" for i, p in enumerate(sorted(yd))}
    # frozen development section C, as reported
    md_frozen = AA.analysis_C(P, y, ["auto", "indep"])
    rep = REPD.read_text().splitlines()
    for src, hdr in (("auto", "### Mask source: eligible fold (Stage 4)"), ("indep", "### Mask source: independent model")):
        want = block(rep, hdr)
        got = block(md_frozen, hdr)
        if got != want:
            sys.exit(f"STOP: development section C not reproduced ({src})")
    checks["development_section_C_rows_equal_REPORT_AMEND_DEV"] = True
    thr_all = json.loads(THRF.read_text())["thresholds"]
    thr_final = {m: float(thr_all[m]["threshold"]) for m in ALL}
    per_all, summ, dist = [], [], []
    for src in ("indep", "auto"):
        keep = {}
        for m in ALL:
            X = AA.wide(P, m, 1, y, AA.thresholds(P, m, y))
            ek = "expert_indep_pass" if src == "indep" and (X.condition == "expert_indep_pass").any() else "expert"
            e = X[X.condition == ek].set_index("patient_id")
            u = X[X.condition == src].set_index("patient_id")
            pid = sorted(set(e.index) & set(u.index))
            yy = np.array([y[p] for p in pid])
            pe, pa = e.loc[pid, "p"].to_numpy(), u.loc[pid, "p"].to_numpy()
            fthr = AA.thresholds(P, m, y)
            tv_fold = np.array([fthr[int(f)] for f in e.loc[pid, "fold"]])
            # the frozen per-fold classes of the report must equal pe >= per-fold threshold
            assert (e.loc[pid, "cls"].to_numpy() == (pe >= tv_fold).astype(int)).all()
            keep[m] = (pid, yy, pe, pa)
            for rule, tv in (("development per-fold (frozen development rule)", tv_fold),
                             ("frozen final", np.full(len(pid), thr_final[m]))):
                per, s, t = measures(pid, yy, pe, pa, tv, key, "development", src, rule, m)
                summ.append(s)
                dist.append(t)
                per_all.append(per)
        for s in summ:
            if s["mask_source"] != src:
                continue
            m = s["model"]
            pid, yy, pe, pa = keep[m]
            if m != "armA":
                s["auroc_loss_minus_armA"], s["mean_abs_dp_minus_armA"] = paired(*[keep["armA"][j] for j in (0, 2, 3)],
                                                                                pid, yy, pe, pa)
            if m != RAD:
                pr, yr, rer, rar = keep[RAD]
                s["auroc_loss_radiomics_minus_model"], s["mean_abs_dp_radiomics_minus_model"] = paired(
                    pid, pe, pa, pr, yr, rer, rar)
    return per_all, summ, dist, key


def main(out):
    out = Path(out)
    checks = {}
    per_f, summ_f, dist_f, y, keyf = final_part(checks)
    per_d, summ_d, dist_d, keyd = dev_part(checks)
    S1 = pd.DataFrame(summ_f + summ_d)
    T1 = pd.DataFrame(dist_f + dist_d)
    PP = pd.concat(per_f + per_d, ignore_index=True)
    # spearman of dlogit, imaging-only vs arm A (same patients), per cohort / source / rule
    rho = []
    for (c, s_, r), g in PP.groupby(["cohort", "mask_source", "threshold_rule"]):
        a = g[g.model == "armA"].set_index("key")
        b = g[g.model == "imaging_only"].set_index("key")
        k = sorted(set(a.index) & set(b.index))
        da = logit(a.loc[k, "p_auto"]) - logit(a.loc[k, "p_expert"])
        db = logit(b.loc[k, "p_auto"]) - logit(b.loc[k, "p_expert"])
        rho.append(dict(cohort=c, mask_source=s_, threshold_rule=r, n=len(k),
                        spearman_dlogit_imaging_only_vs_armA=float(pd.Series(da).corr(pd.Series(db), method="spearman")),
                        spearman_p_expert_imaging_only_vs_armA=float(
                            pd.Series(a.loc[k, "p_expert"].to_numpy()).corr(pd.Series(b.loc[k, "p_expert"].to_numpy()),
                                                                             method="spearman"))))
    R = pd.DataFrame(rho)
    S1.to_csv(out / "imaging_only_stability.csv", index=False, float_format="%.6f")
    T1.to_csv(out / "imaging_only_threshold_distance.csv", index=False, float_format="%.6f")
    PP[PP.model.isin(["imaging_only", "armA"])].sort_values(["cohort", "mask_source", "threshold_rule", "model", "key"]) \
        .to_csv(out / "imaging_only_per_patient.csv", index=False, float_format="%.6f")
    R.to_csv(out / "imaging_only_vs_armA_correlation.csv", index=False, float_format="%.3f")
    src = {str(f): sha(f) for f in [PRED, REPF, THRF, SPLIT, APPB, PHASEB, DETC / "detinf_predictions.csv",
                                     DETD / "detinf_predictions.csv", DETC / "detinf_errors.csv",
                                     DETD / "detinf_errors.csv", RADC, RADD, REPD, LABDEV] + CODE}
    (out / "q3_checks.json").write_text(json.dumps(dict(checks=checks, sources=src), indent=1, default=str))
    print(json.dumps(checks, indent=1, default=str))
    cols = ["cohort", "mask_source", "threshold_rule", "model", "n", "mean_abs_dp_ci", "abs_dp_median", "abs_dlogit_median",
            "abs_dlogit_mean", "crossings", "corrections", "new_errors", "mean_abs_dp_minus_armA", "mean_abs_dp_radiomics_minus_model",
            "auroc_diff"]
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(S1[S1.model.isin(["imaging_only", "armA", RAD])][cols].to_string(index=False))
        print(R.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
