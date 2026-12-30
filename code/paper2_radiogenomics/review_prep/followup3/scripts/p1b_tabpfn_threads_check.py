"""POST HOC diagnostic (follow-up 3, 28 Dec 2026), for P1.2. p1b_tabpfn_batch_check.json showed that TabPFN
predictions do NOT depend on the other rows of the call (differences <= 3.3e-7), but that the fold-1 TabPFN refit
differs from Gate 0 by up to 0.039 even when the development fold is predicted alone. Gate 0 (gate0.py _init) and
Stage 6 (analyse_stage6.sh: OMP_NUM_THREADS=1) ran TabPFN with ONE CPU thread; p1b ran multithreaded.
This check: fold 1 only, one thread, set before torch is imported (run with OMP_NUM_THREADS=1 in the environment).
  OMP_NUM_THREADS=1 ~/venvs/gate0/bin/python -I -B p1b_tabpfn_threads_check.py <out_dir>
"""
import json
import os
import sys
import time
from pathlib import Path

assert os.environ.get("OMP_NUM_THREADS") == "1", "run with OMP_NUM_THREADS=1"
import torch  # noqa: E402

torch.set_num_threads(1)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_final/mac"))
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup3/scripts"))
import phase_b as PB  # noqa: E402
from p1b_radiomics_folds import G0OOF, RAD, condition_matrix  # noqa: E402


def main(out):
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
    p = gs.predict_proba(M[te])[:, c1]
    r = dict(fold=k, torch_threads=torch.get_num_threads(), classifier=GM.chosen_name(est),
             best_params=str({a: v for a, v in gs.best_params_.items() if a not in ("clf", "sel")}),
             dev_alone_vs_gate0_max_abs_diff=float(np.abs(p - O.loc[D.patient_id[te], RAD].to_numpy()).max()),
             seconds=round(time.time() - t0, 1))
    (Path(out) / "p1b_tabpfn_threads_check.json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
