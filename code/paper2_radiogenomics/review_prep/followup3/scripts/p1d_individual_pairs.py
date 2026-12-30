"""POST HOC, descriptive (follow-up 3, 29 Dec 2026), P1.4: individual vs individual and ensemble vs ensemble, from the
outputs of p1a (15 deep fits per model) and p1b2 (5 radiomics + age fold models, their mean, the final refit).
Per subset and mask source: median (min-max) mean |dp| of the single models; number of (deep fit, radiomics fold
model) pairs, out of 75, in which the deep fit has the smaller mean |dp|; the two ensembles side by side.
  ~/venvs/gate0/bin/python -I -B p1d_individual_pairs.py <out_dir>
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def main(out):
    out = Path(out)
    A = pd.read_csv(out / "p1a_individual_deep_final.csv")
    R = pd.read_csv(out / "p1b2_radiomics_folds_stability.csv")
    rows = []
    for src in ("indep", "auto"):
        for coh in ("heldout", "ucsd", "pooled"):
            rf = R[(R.mask_source == src) & (R.cohort == coh) & R.unit.str.startswith("fold model")].mean_abs_dp.to_numpy()
            re = R[(R.mask_source == src) & (R.cohort == coh) & (R.unit == "mean of the 5 fold models")].iloc[0]
            rs = R[(R.mask_source == src) & (R.cohort == coh) & (R.unit == "final single refit (as reported)")].iloc[0]
            for m in ("armA", "imaging_only"):
                a = A[(A.model == m) & (A.mask_source == src) & (A.cohort == coh)]
                af = a[a.unit == "individual fit"].mean_abs_dp.to_numpy()
                ae = a[a.unit == "ensemble (as reported)"].iloc[0]
                if len(af) != 15 or len(rf) != 5:
                    sys.exit("STOP: expected 15 deep fits and 5 radiomics fold models")
                rows.append(dict(mask_source=src, cohort=coh, n=int(re.n), deep_model=m,
                                 deep_fits_median=np.median(af), deep_fits_min=af.min(), deep_fits_max=af.max(),
                                 radiomics_folds_median=np.median(rf), radiomics_folds_min=rf.min(), radiomics_folds_max=rf.max(),
                                 pairs_deep_more_stable_of_75=int((af[:, None] < rf[None, :]).sum()),
                                 deep_ensemble=ae.mean_abs_dp, radiomics_mean_of_5=re.mean_abs_dp,
                                 radiomics_final_refit=rs.mean_abs_dp,
                                 deep_ensemble_crossings=int(ae.crossings), radiomics_mean_of_5_crossings=int(re.crossings),
                                 deep_ensemble_dlogit=ae.median_abs_dlogit, radiomics_mean_of_5_dlogit=re.median_abs_dlogit))
    D = pd.DataFrame(rows)
    D.to_csv(out / "p1d_individual_pairs.csv", index=False, float_format="%.6f")
    pd.set_option("display.width", 250)
    print(D.round(3).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
