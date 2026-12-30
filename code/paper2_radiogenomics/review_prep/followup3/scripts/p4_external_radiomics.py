"""POST HOC, descriptive (review preparation, follow-up 3 of 28 Dec 2026), P4: the external radiomics + age result.
Frozen final radiomics + age model (one refit on all 189 development patients), frozen features (Gate 0 development
table; LOCKED held-out table; Phase A UCSD-PTGBM conditions), expert masks, first post-treatment examination. No fitting,
no tuning; nothing is chosen from it.

Reproduction first (stops on any difference): the frozen model gives the reported probabilities of
predictions_all_conditions.csv (all conditions) and the reported AUROCs: held-out 0.915 (46), UCSD-PTGBM 0.602 (122),
0.727 on the 112 UCSD-PTGBM patients with eligible-fold masks, arm A 0.798 on the same 112 (REPORT_FINAL.md lines 20,
325, 305-306).
Then: (1) the 10 UCSD-PTGBM patients without eligible-fold masks (counts, IDH class, Appendix B columns);
(2) classifier, hyperparameters and the features with a non-zero coefficient (names; age or not);
(3) per selected feature: mean, SD, missing count by cohort (development / held-out / UCSD-PTGBM), standardised mean
difference vs development; shift on the model scale; (4) linear predictor (decision function) by cohort and IDH class,
split into the age part and the imaging part; AUROC of each part. Counts only; no identifier is written.
  ~/venvs/gate0/bin/python -I -B p4_external_radiomics.py <out_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_final/mac"))
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup3/scripts"))
import phase_b as PB  # noqa: E402
from p1b_radiomics_folds import condition_matrix, labels  # noqa: E402

RAD = PB.RAD
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
WANT = {"heldout_46": 0.915, "ucsd_122": 0.602, "ucsd_112": 0.727, "armA_ucsd_112": 0.798}


def smd(a, b):
    a, b = a[~np.isnan(a)], b[~np.isnan(b)]
    s = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / s) if s > 0 else float("nan")


def main(out):
    out = Path(out)
    checks = {}
    G = PB.g0()
    S = PB.S
    sp = G.specs(G.ALP)[RAD]
    y, U = labels()
    Mc, meta, radcols, volcols = condition_matrix(G, sp)
    est = PB.frozen_model(RAD)
    if Mc.shape[1] != len(radcols) + 1:
        sys.exit("STOP: matrix is not radiomics + age")
    pf = est.predict_proba(Mc)[:, 1]
    P = pd.read_csv(PRED)
    chk = meta.assign(p_new=pf).merge(P[P.model == RAD][["scan_id", "condition", "p"]], on=["scan_id", "condition"])
    checks["R1_probabilities_max_abs_diff"] = float(np.abs(chk.p_new - chk.p).max())
    if checks["R1_probabilities_max_abs_diff"] > 1e-12 or len(chk) != len(meta):
        sys.exit("STOP R1")
    X = meta.assign(p=pf)
    ex = X[(X.condition == "expert") & (X.visit == 1)]
    hel = ex[(ex.set == "alptdg_heldout") & ex.patient_id.isin(y)]
    uc = ex[(ex.set == "ucsd") & ex.patient_id.isin(U)]
    have_auto = set(X[(X.set == "ucsd") & (X.condition == "auto") & (X.visit == 1)].patient_id)
    uc112 = uc[uc.patient_id.isin(have_auto)]
    A = P[(P.model == "armA") & (P.condition == "expert") & (P.visit == 1) & (P.set == "ucsd")]
    A112 = A[A.patient_id.isin(set(uc112.patient_id))]
    auc = lambda d: float(S.auc(d.patient_id.map(y).to_numpy(), d.p.to_numpy()))  # noqa: E731
    got = {"heldout_46": (len(hel), auc(hel)), "ucsd_122": (len(uc), auc(uc)), "ucsd_112": (len(uc112), auc(uc112)),
           "armA_ucsd_112": (len(A112), auc(A112))}
    checks["R2_aurocs"] = {k: dict(n=n, auroc=round(a, 6), reported=WANT[k]) for k, (n, a) in got.items()}
    if any(round(a, 3) != WANT[k] for k, (n, a) in got.items()) or [got[k][0] for k in WANT] != [46, 122, 112, 112]:
        sys.exit(f"STOP R2: {checks['R2_aurocs']}")
    # (1) the 10 patients without eligible-fold masks
    ten = sorted(set(uc.patient_id) - have_auto)
    apb = pd.read_csv(PB.APPB / "ucsd_patients_appendix_b.csv", usecols=["patient_id", "folds_seen", "seg_eligible"])
    apb = apb[apb.patient_id.isin(ten)]
    checks["ucsd_without_eligible_fold_masks"] = dict(
        n=len(ten), idh_mutant=int(sum(y[p] for p in ten)), idh_wildtype=int(sum(1 - y[p] for p in ten)),
        appendix_b_seg_eligible=apb.seg_eligible.astype(str).value_counts().to_dict(),
        appendix_b_folds_seen=apb.folds_seen.astype(str).value_counts().to_dict(),
        ucsd_122_idh_mutant=int(sum(y[p] for p in uc.patient_id)), ucsd_112_idh_mutant=int(sum(y[p] for p in uc112.patient_id)))
    # descriptive: how the frozen models classify these 10 (frozen thresholds); counts only
    thr = PB.frozen_thresholds()
    for mname, d in ((RAD, uc), ("armA", A)):
        d10 = d[d.patient_id.isin(ten)]
        yy, pp = d10.patient_id.map(y).to_numpy(), d10.p.to_numpy()
        allp = d.p.to_numpy()
        checks["ucsd_without_eligible_fold_masks"][f"{mname}_at_frozen_threshold"] = dict(
            threshold=thr[mname], mutant_predicted_mutant=int(((pp >= thr[mname]) & (yy == 1)).sum()),
            wildtype_predicted_mutant=int(((pp >= thr[mname]) & (yy == 0)).sum()),
            mutant_rank_percentile_among_122=[round(float((allp < v).mean() * 100), 1) for v in sorted(pp[yy == 1])],
            wildtype_median_rank_percentile_among_122=round(float(np.median([(allp < v).mean() * 100 for v in pp[yy == 0]])), 1))
    # (2) classifier and selected features
    names = list(radcols) + ["age"]
    n1 = np.asarray(est.named_steps["impute"].get_feature_names_out(names))
    n2 = n1[est.named_steps["var"].get_support()]
    n3 = n2[est.named_steps["corr"].keep_]
    clf = est.named_steps["clf"]
    coef = clf.coef_.ravel()
    sel = est.named_steps.get("sel")
    info = dict(steps=[k for k, _ in est.steps], sel=str(sel), classifier=type(clf).__name__,
                params={k: v for k, v in clf.get_params().items() if k in ("penalty", "C", "solver", "class_weight", "max_iter", "l1_ratio")},
                intercept=float(clf.intercept_[0]), input_columns=len(names), after_imputation_with_indicators=len(n1),
                after_variance_filter=len(n2), after_correlation_filter=len(n3), nonzero_coefficients=int((coef != 0).sum()))
    F = pd.DataFrame(dict(feature=n3, coef=coef)).query("coef != 0").assign(abs_coef=lambda d: d.coef.abs())
    F = F.sort_values("abs_coef", ascending=False).reset_index(drop=True)
    info["age_among_nonzero"] = [f for f in F.feature if "age" == f or f.endswith("_age") or f == "missingindicator_age"]
    F.to_csv(out / "p4_selected_features.csv", index=False, float_format="%.6f")
    # development matrix (Gate 0 tables; the loader refuses held-out patients)
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    D = G.cohort_data(G.ALP, T, fold_of)
    Xr, Xv, age = G.features(D.scan_id, T, radcols, volcols)
    Md = G.matrix(sp, Xr, Xv, age, None, 0)
    yd = D.idh_binary.to_numpy()
    info["development_rows"] = int(len(Md))
    # matrices by cohort (raw and model scale)
    idx_h = hel.index.to_numpy()
    idx_u = uc.index.to_numpy()
    coh = {"development (189, in sample)": (Md, yd), "held-out (46)": (Mc[idx_h], hel.patient_id.map(y).to_numpy()),
           "UCSD-PTGBM (122)": (Mc[idx_u], uc.patient_id.map(y).to_numpy())}
    pre = est[:-1]
    agecols = [i for i, f in enumerate(n3) if f in ("age", "missingindicator_age")]
    shift_rows, score_rows, part_rows = [], [], []
    Zd = pre.transform(Md)
    for cname, (M, yy) in coh.items():
        Z = pre.transform(M)
        lp = est.decision_function(M)
        if np.abs(lp - (Z @ coef + clf.intercept_[0])).max() > 1e-9:
            sys.exit("STOP: decomposition of the linear predictor")
        a_part = Z[:, agecols] @ coef[agecols]
        i_part = lp - a_part - clf.intercept_[0]
        for g, m in (("all", np.ones(len(yy), bool)), ("IDH-mutant", yy == 1), ("IDH-wildtype", yy == 0)):
            score_rows.append(dict(cohort=cname, idh=g, n=int(m.sum()), linear_predictor_mean=lp[m].mean(),
                                   linear_predictor_sd=lp[m].std(ddof=1), age_part_mean=a_part[m].mean(),
                                   imaging_part_mean=i_part[m].mean(), intercept=clf.intercept_[0],
                                   probability_mean=float(est.predict_proba(M)[m, 1].mean())))
        part_rows.append(dict(cohort=cname, n=len(yy), n_mut=int(yy.sum()), auroc_model=float(S.auc(yy, lp)),
                              auroc_age_part=float(S.auc(yy, a_part)), auroc_imaging_part=float(S.auc(yy, i_part)),
                              auroc_age_raw=float(S.auc(yy, M[:, -1]))))
        for _, r in F.iterrows():
            j = list(n3).index(r.feature)
            raw = M[:, names.index(r.feature)] if r.feature in names else np.full(len(M), np.nan)
            rawd = Md[:, names.index(r.feature)] if r.feature in names else np.full(len(Md), np.nan)
            zc = Z[:, j]
            shift_rows.append(dict(feature=r.feature, coef=r.coef, cohort=cname, n=len(M), n_missing=int(np.isnan(raw).sum()),
                                   mean=np.nanmean(raw), sd=np.nanstd(raw, ddof=1), smd_vs_development=smd(raw, rawd),
                                   model_scale_mean=zc.mean(), model_scale_mean_mut=zc[yy == 1].mean(),
                                   model_scale_mean_wt=zc[yy == 0].mean(),
                                   contribution_shift_vs_development=r.coef * (zc.mean() - Zd[:, j].mean())))
    # all radiomics columns: how large is the general shift (expert masks, visit 1)
    allr = []
    for cname, (M, yy) in list(coh.items())[1:]:
        d = np.array([smd(M[:, j], Md[:, j]) for j in range(len(radcols))])
        d = d[~np.isnan(d)]
        allr.append(dict(cohort=cname, n_features=len(d), median_abs_smd=float(np.median(np.abs(d))),
                         share_abs_smd_gt_0_5=float((np.abs(d) > 0.5).mean()), share_abs_smd_gt_1=float((np.abs(d) > 1).mean()),
                         age_smd=smd(M[:, -1], Md[:, -1]), age_mean=float(np.nanmean(M[:, -1])), dev_age_mean=float(np.nanmean(Md[:, -1]))))
    pd.DataFrame(allr).to_csv(out / "p4_all_features_shift.csv", index=False, float_format="%.6f")
    print(pd.DataFrame(allr).to_string())
    pd.DataFrame(shift_rows).to_csv(out / "p4_feature_shift.csv", index=False, float_format="%.6f")
    pd.DataFrame(score_rows).to_csv(out / "p4_score_by_cohort.csv", index=False, float_format="%.6f")
    pd.DataFrame(part_rows).to_csv(out / "p4_auroc_parts.csv", index=False, float_format="%.6f")
    (out / "p4_classifier.json").write_text(json.dumps(info, indent=1, default=str))
    (out / "p4_checks.json").write_text(json.dumps(checks, indent=1, default=str))
    print(json.dumps(checks, indent=1, default=str))
    print(json.dumps(info, indent=1, default=str))
    print(F.head(25).to_string())
    print(pd.DataFrame(score_rows).to_string())
    print(pd.DataFrame(part_rows).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
