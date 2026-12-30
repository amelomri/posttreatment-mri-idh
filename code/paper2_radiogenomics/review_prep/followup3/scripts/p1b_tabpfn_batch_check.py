"""POST HOC diagnostic (follow-up 3, 28 Dec 2026), for P1.2. p1b_radiomics_folds.py stopped at R3 fold 1 (the nested
search chose TabPFN; development out-of-fold predictions differed from Gate 0 by up to 0.039 when the held-out and
UCSD-PTGBM condition rows were predicted in the same call). Question: do TabPFN predictions depend on the other rows of
the same predict call? Fold 1 only, frozen Gate 0 code and settings (g0.models._search = the search of fit_predict).
  a) development fold 1 alone                      -> vs Gate 0 out-of-fold (expected 0)
  b) development fold 1 + all condition rows       -> as p1b
  c) development fold 1 + held-out rows only; d) + UCSD-PTGBM rows only
  e) condition rows predicted one at a time (first 60 rows of each set) vs in one call
No identifier is written.
  ~/venvs/gate0/bin/python -I -B p1b_tabpfn_batch_check.py <out_dir>
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_final/mac"))
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup3/scripts"))
import phase_b as PB  # noqa: E402
from p1b_radiomics_folds import G0OOF, RAD, condition_matrix  # noqa: E402


def main(out):
    out = Path(out)
    t0 = time.time()
    G = PB.g0()
    from g0 import models as GM
    sp = G.specs(G.ALP)[RAD]
    Mc, meta, radcols, volcols = condition_matrix(G, sp)
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    D = G.cohort_data(G.ALP, T, fold_of)
    Xr, Xv, age = G.features(D.scan_id, T, radcols, volcols)
    M = G.matrix(sp, Xr, Xv, age, None, 0)
    yd = D.idh_binary.to_numpy()
    O = pd.read_parquet(G0OOF).set_index("patient_id")
    k = 1
    tr, te = D.fold.to_numpy() != k, D.fold.to_numpy() == k
    gs = GM._search(sp["learner"], M[tr], yd[tr], G.G["seed"], G.G["inner_cv_folds"], G.G["tabpfn_max_features"],
                    G.G["tabpfn_device"])
    est = gs.best_estimator_
    c1 = list(est.classes_).index(1)
    pr = lambda X: gs.predict_proba(X)[:, c1]  # noqa: E731
    ref = O.loc[D.patient_id[te], RAD].to_numpy()
    n = int(te.sum())
    h = (meta.set == "alptdg_heldout").to_numpy()
    u = (meta.set == "ucsd").to_numpy()
    r = dict(fold=k, classifier=GM.chosen_name(est), best_params=str(gs.best_params_), fit_seconds=round(time.time() - t0, 1))
    r["a_dev_alone_vs_gate0"] = float(np.abs(pr(M[te]) - ref).max())
    r["b_dev_with_all_conditions_vs_gate0"] = float(np.abs(pr(np.vstack([M[te], Mc]))[:n] - ref).max())
    r["c_dev_with_heldout_rows_vs_gate0"] = float(np.abs(pr(np.vstack([M[te], Mc[h]]))[:n] - ref).max())
    r["d_dev_with_ucsd_rows_vs_gate0"] = float(np.abs(pr(np.vstack([M[te], Mc[u]]))[:n] - ref).max())
    pall = pr(Mc)
    ph, pu = pr(Mc[h]), pr(Mc[u])
    r["heldout_rows: alone-set call vs all-conditions call, max abs diff"] = float(np.abs(ph - pall[h]).max())
    r["ucsd_rows: alone-set call vs all-conditions call, max abs diff"] = float(np.abs(pu - pall[u]).max())
    one = []
    for nm, m in (("heldout", h), ("ucsd", u)):
        ix = np.flatnonzero(m)[:60]
        s = np.array([pr(Mc[i:i + 1])[0] for i in ix])
        one.append(dict(set=nm, rows=len(ix), max_abs_diff_single_vs_all_call=float(np.abs(s - pall[ix]).max()),
                        median_abs_diff_single_vs_all_call=float(np.median(np.abs(s - pall[ix]))),
                        max_abs_diff_single_vs_set_call=float(np.abs(s - (ph if nm == "heldout" else pu)[:len(ix)]).max())))
    r["e_single_row_calls"] = one
    r["seconds"] = round(time.time() - t0, 1)
    (out / "p1b_tabpfn_batch_check.json").write_text(json.dumps(r, indent=1, default=str))
    print(json.dumps(r, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1])
