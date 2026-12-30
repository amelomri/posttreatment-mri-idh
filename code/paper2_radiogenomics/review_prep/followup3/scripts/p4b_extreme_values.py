"""POST HOC, descriptive (follow-up 3, 28 Dec 2026), P4.3 continued: extreme feature values on the model scale.
Same frozen model, features and patients as p4_external_radiomics.py (reproduces its AUROCs first; stops on any
difference). Per cohort: SD of the age part and of the imaging part of the linear predictor; number of patients with
at least one selected feature beyond |z| > 5 or > 10 on the model scale (z = the pipeline-standardised value, i.e. in
development standard deviations), by IDH class; which features; the AUROC without those patients (descriptive only, not
a re-analysis; nothing is chosen from it). Counts only; no identifier is written.
  ~/venvs/gate0/bin/python -I -B p4b_extreme_values.py <out_dir>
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
WANT = {"held-out (46)": 0.915, "UCSD-PTGBM (122)": 0.602}


def main(out):
    out = Path(out)
    G = PB.g0()
    S = PB.S
    sp = G.specs(G.ALP)[RAD]
    y, U = labels()
    Mc, meta, radcols, volcols = condition_matrix(G, sp)
    est = PB.frozen_model(RAD)
    ex = meta[(meta.condition == "expert") & (meta.visit == 1)]
    hel = ex[(ex.set == "alptdg_heldout") & ex.patient_id.isin(y)]
    uc = ex[(ex.set == "ucsd") & ex.patient_id.isin(U)]
    names = list(radcols) + ["age"]
    n1 = np.asarray(est.named_steps["impute"].get_feature_names_out(names))
    n3 = n1[est.named_steps["var"].get_support()][est.named_steps["corr"].keep_]
    clf = est.named_steps["clf"]
    coef = clf.coef_.ravel()
    nz = np.flatnonzero(coef)
    agecols = [i for i, f in enumerate(n3) if f in ("age", "missingindicator_age")]
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    D = G.cohort_data(G.ALP, T, fold_of)
    Xr, Xv, age = G.features(D.scan_id, T, radcols, volcols)
    Md = G.matrix(sp, Xr, Xv, age, None, 0)
    coh = {"development (189, in sample)": (Md, D.idh_binary.to_numpy()),
           "held-out (46)": (Mc[hel.index.to_numpy()], hel.patient_id.map(y).to_numpy()),
           "UCSD-PTGBM (122)": (Mc[uc.index.to_numpy()], uc.patient_id.map(y).to_numpy())}
    rows, feats = [], []
    for c, (M, yy) in coh.items():
        Z = est[:-1].transform(M)
        lp = est.decision_function(M)
        a = Z[:, agecols] @ coef[agecols]
        im = lp - a - clf.intercept_[0]
        if c in WANT and round(float(S.auc(yy, lp)), 3) != WANT[c]:
            sys.exit(f"STOP: {c} AUROC")
        Zs = np.abs(Z[:, nz])
        r = dict(cohort=c, n=len(yy), n_mut=int(yy.sum()), sd_linear_predictor=lp.std(ddof=1), sd_age_part=a.std(ddof=1),
                 sd_imaging_part=im.std(ddof=1), median_imaging_part_mut=float(np.median(im[yy == 1])),
                 median_imaging_part_wt=float(np.median(im[yy == 0])), auroc=float(S.auc(yy, lp)),
                 max_abs_z_selected=float(Zs.max()))
        for k in (5, 10):
            m = (Zs > k).any(axis=1)
            r[f"patients_any_abs_z_gt_{k}"] = int(m.sum())
            r[f"of_them_idh_mutant_{k}"] = int(yy[m].sum())
            keep = ~m
            r[f"auroc_without_them_{k}"] = float(S.auc(yy[keep], lp[keep])) if 0 < yy[keep].sum() < keep.sum() else np.nan
            r[f"n_without_them_{k}"] = int(keep.sum())
        rows.append(r)
        for j in nz:
            zj = np.abs(Z[:, j])
            if (zj > 5).any():
                feats.append(dict(cohort=c, feature=n3[j], coef=coef[j], patients_abs_z_gt_5=int((zj > 5).sum()),
                                  of_them_idh_mutant=int(yy[zj > 5].sum()), max_abs_z=float(zj.max()),
                                  max_abs_contribution=float(np.abs(coef[j] * Z[:, j]).max())))
    R, F = pd.DataFrame(rows), pd.DataFrame(feats)
    R.to_csv(out / "p4b_extreme_values_by_cohort.csv", index=False, float_format="%.6f")
    F.to_csv(out / "p4b_extreme_values_features.csv", index=False, float_format="%.6f")
    pd.set_option("display.width", 250)
    print(R.T.to_string())
    print(F.to_string())


if __name__ == "__main__":
    main(sys.argv[1])
