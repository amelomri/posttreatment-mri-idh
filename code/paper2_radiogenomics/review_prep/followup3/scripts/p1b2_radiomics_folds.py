"""POST HOC, descriptive (follow-up 3, 28 Dec 2026), P1.2, second version. The first version (p1b_radiomics_folds.py,
kept unchanged with its log) stopped at R3 fold 1: the nested search chose TabPFN, and its development predictions
differed from Gate 0 by up to 0.039. Diagnosis:
  - p1b_tabpfn_batch_check.json: TabPFN predictions do not depend on the other rows of the predict call
    (one row at a time vs one call: <= 3.3e-7); the difference was there with the development fold predicted alone;
  - Gate 0 (g0/gate0.py _init: OMP_NUM_THREADS=1, torch.set_num_threads(1)) and Stage 6 (analyse_stage6.sh:
    OMP_NUM_THREADS=1) ran with ONE CPU thread; the first version ran multithreaded;
  - p1b_tabpfn_threads_check.json: with one thread, fold 1 reproduces Gate 0 exactly.
This version therefore runs with one thread (as Gate 0 and Stage 6), predicts the development test fold in its own
call (must reproduce the Gate 0 out-of-fold predictions exactly: R3; stops otherwise) and all condition rows in one
call. Same checks R1-R2 as the first version; same stability measures (p1a.point), frozen threshold 0.4886.
Nothing is selected or tuned from these results. No identifier is written.
  OMP_NUM_THREADS=1 ~/venvs/gate0/bin/python -I -B p1b2_radiomics_folds.py <out_dir>
"""
import os
import sys

assert os.environ.get("OMP_NUM_THREADS") == "1", "run with OMP_NUM_THREADS=1 (as Gate 0 and Stage 6)"
import torch  # noqa: E402

torch.set_num_threads(1)
import json  # noqa: E402
import time  # noqa: E402
from pathlib import Path

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_final/mac"))
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup3/scripts"))
import phase_b as PB  # noqa: E402
from p1a_individual_deep import pair, point  # noqa: E402
from p1b_radiomics_folds import G0OOF, PRED, RAD, TABLE3, condition_matrix, labels  # noqa: E402


def main(out):
    out = Path(out)
    t0 = time.time()
    checks = {}
    G = PB.g0()
    from g0 import models as GM
    sp = G.specs(G.ALP)[RAD]
    thr = PB.frozen_thresholds()[RAD]
    y, U = labels()
    Mc, meta, radcols, volcols = condition_matrix(G, sp)
    P = pd.read_csv(PRED)
    pf = PB.frozen_model(RAD).predict_proba(Mc)[:, 1]
    chk = meta.assign(p_new=pf).merge(P[P.model == RAD][["scan_id", "condition", "p"]], on=["scan_id", "condition"],
                                      how="outer", indicator=True)
    d1 = float(np.abs(chk.p_new - chk.p).max())
    checks["R1_final_model_reproduces_predictions_all_conditions"] = dict(rows=len(chk), max_abs_diff=d1,
                                                                         unmatched=int((chk._merge != "both").sum()))
    if d1 > 1e-12 or (chk._merge != "both").any():
        sys.exit(f"STOP R1: {checks}")
    sets = {"heldout": lambda X: X[X.set == "alptdg_heldout"],
            "ucsd": lambda X: X[(X.set == "ucsd") & X.patient_id.isin(U)],
            "pooled": lambda X: X[(X.set == "alptdg_heldout") | ((X.set == "ucsd") & X.patient_id.isin(U))]}
    Xf = meta.assign(p=pf)
    for coh, f in sets.items():
        r = point(*pair(f(Xf), y, "indep"), thr)
        if (round(r["mean_abs_dp"] + 1e-12, 3), r["corrections"], r["new_errors"]) != TABLE3[coh]:
            sys.exit(f"STOP R2 {coh}")
    checks["R2_table3_radiomics_cells_reproduced"] = True
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    D = G.cohort_data(G.ALP, T, fold_of)
    Xr, Xv, age = G.features(D.scan_id, T, radcols, volcols)
    M = G.matrix(sp, Xr, Xv, age, None, 0)
    yd = D.idh_binary.to_numpy()
    O = pd.read_parquet(G0OOF).set_index("patient_id")
    preds, info = {}, []
    for k in range(5):
        t1 = time.time()
        tr, te = D.fold.to_numpy() != k, D.fold.to_numpy() == k
        gs = GM._search(sp["learner"], M[tr], yd[tr], G.G["seed"], G.G["inner_cv_folds"], G.G["tabpfn_max_features"],
                        G.G["tabpfn_device"])
        est = gs.best_estimator_
        c1 = list(est.classes_).index(1)
        pr = lambda X: gs.predict_proba(X)[:, c1]  # noqa: E731
        dk = float(np.abs(pr(M[te]) - O.loc[D.patient_id[te], RAD].to_numpy()).max())
        if dk > 1e-12:
            sys.exit(f"STOP R3 fold {k}: {dk}")
        t2 = time.time()
        pb = pr(Mc)
        bp = {a: (GM.chosen_name(est) if a == "clf" else ("SelectKBest" if a == "sel" and v != "passthrough" else v))
              for a, v in gs.best_params_.items()}
        info.append(dict(fold=k, n_train=int(tr.sum()), n_mut_train=int(yd[tr].sum()), classifier=GM.chosen_name(est),
                         best_params=str(bp), best_inner_auc=float(gs.best_score_), max_abs_diff_vs_gate0_oof=dk,
                         fit_seconds=round(t2 - t1, 1), predict_seconds=round(time.time() - t2, 1)))
        print(info[-1], flush=True)
        preds[k] = pb
    checks["R3_fold_models_reproduce_gate0_oof"] = [dict(fold=i["fold"], max_abs_diff=i["max_abs_diff_vs_gate0_oof"]) for i in info]
    pd.DataFrame(info).to_csv(out / "p1b2_fold_models.csv", index=False)
    rows = []
    checks["torch_threads"] = torch.get_num_threads()
    units = {f"fold model {k}": preds[k] for k in range(5)}
    units["mean of the 5 fold models"] = np.mean([preds[k] for k in range(5)], axis=0)
    units["final single refit (as reported)"] = pf
    for u, p in units.items():
        X = meta.assign(p=p)
        for coh, f in sets.items():
            for src in ("indep", "auto"):
                rows.append(dict(model=RAD, unit=u, classifier=info[int(u.split()[-1])]["classifier"]
                                 if u.startswith("fold model") else "", cohort=coh, mask_source=src, threshold=thr,
                                 **point(*pair(f(X), y, src), thr)))
    R = pd.DataFrame(rows)
    R.to_csv(out / "p1b2_radiomics_folds_stability.csv", index=False, float_format="%.6f")
    checks["run_seconds"] = round(time.time() - t0, 1)
    (out / "p1b2_checks.json").write_text(json.dumps(checks, indent=1, default=str))
    print(json.dumps(checks, indent=1, default=str))
    pd.set_option("display.width", 250)
    print(R[["mask_source", "unit", "classifier", "cohort", "n", "mean_abs_dp", "median_abs_dlogit",
                                       "crossings", "auroc_expert"]].to_string())


if __name__ == "__main__":
    main(sys.argv[1])
