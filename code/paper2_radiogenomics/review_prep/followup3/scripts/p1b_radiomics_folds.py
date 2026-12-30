"""POST HOC, descriptive (review preparation, follow-up 3 of 28 Dec 2026), P1.2: a radiomics + age ENSEMBLE comparable
to the 15-model deep ensembles. The 5 outer-fold models of the nested Gate 0 pipeline were not saved; they are refitted
here on the CPU with the frozen Gate 0 code and settings, exactly as the frozen Stage 6 code did (stage6_mac.py rq3rad:
g0.models.fit_predict on the other four folds), applied to the held-out and UCSD-PTGBM radiomics features of every
condition (the features used for Table 3), and averaged. Nothing is selected or tuned from these results.

Reproduction first (stops on any difference):
  R1 the frozen final radiomics + age model (one refit on all 189), applied to the condition features rebuilt as in
     phase_b.radiomics_table, gives the radiomics + age probabilities of predictions_all_conditions.csv exactly;
  R2 the pairing of phaseb_lib.section_C on those probabilities gives the Table 3 radiomics + age cells;
  R3 each refitted fold model reproduces the Gate 0 out-of-fold predictions of its outer fold exactly.
Then: stability (as p1a) of each fold model and of their mean, frozen radiomics + age threshold (0.4886), visit 1,
held-out 46 / UCSD-PTGBM 122 / pooled 168, independent (main) and eligible-fold masks. No identifier is written.
  ~/venvs/gate0/bin/python -I -B p1b_radiomics_folds.py <out_dir>
"""
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_final/mac"))
sys.path.insert(0, str(H / "paper2_radiogenomics/review_prep/followup3/scripts"))
import phase_b as PB  # noqa: E402  (frozen Phase B, read-only; only its loaders are used)
from p1a_individual_deep import pair, point  # noqa: E402

RAD = PB.RAD
PA = H / "paper2_final_results/L2/final_20261218_2210/shared/PHASE_A"
PRED = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv"
G0OOF = PB.G0RUN / "outputs/gate0_TRUE/oof_UCSF-ALPTDG.parquet"
TABLE3 = {"heldout": (0.100, 1, 4), "ucsd": (0.156, 17, 10), "pooled": (0.140, 18, 14)}


def labels():
    """held-out (46) and analysed UCSD-PTGBM (122) labels, as q3_imaging_only_stability.final_part"""
    pat = pd.read_csv(PB.SPLIT / "patients.csv", usecols=["patient_id", "idh", "split"])
    hel = pat[(pat.split == "heldout") & pat.idh.isin(["mutant", "wildtype"])]
    excl = re.findall(r'U\.patient_id != "([^"]+)"', (H / "paper2_radiogenomics/lambda_final/mac/phase_b.py").read_text())
    U = pd.read_csv(PB.APPB / "ucsd_patients_appendix_b.csv", usecols=["patient_id", "idh", "idh_src"])
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    yh = {p: int(i == "mutant") for p, i in zip(hel.patient_id, hel.idh)}
    yu = {p: int(i == "mutant") for p, i in zip(U.patient_id, U.idh)}
    return {**yh, **yu}, set(yu)


def condition_matrix(G, sp):
    """the condition feature matrix of phase_b.radiomics_table (Phase A conditions + LOCKED held-out expert)"""
    Lk = PB.locked({})
    C = pd.read_csv(PA / "conditions.csv")
    R = pd.read_csv(PA / "radiomics_conditions.csv")
    V = pd.read_csv(PA / "volumetric_conditions.csv")
    radcols = [c for c in Lk["rad"].columns if "__" in c]
    volcols = [c for c in Lk["vol"].columns if c not in G.META]
    F = R.set_index("scan_id").reindex(columns=radcols)
    W = V.set_index("scan_id").reindex(index=F.index, columns=volcols)
    cc = C.set_index("scan_id").loc[F.index]
    MA = G.matrix(sp, F.to_numpy(float), W.to_numpy(float), cc.age.to_numpy(float), None, 0)
    A = cc.reset_index()[["scan_id", "base_scan", "condition", "patient_id", "set", "visit"]]
    E = C[(C.set == "alptdg_heldout") & (C.condition == "expert")]
    T = dict(rad=Lk["rad"], vol=Lk["vol"], age=Lk["age"])
    Xr, Xv, ag = G.features(E.base_scan, T, radcols, volcols)
    MB = G.matrix(sp, Xr, Xv, ag, None, 0)
    Bm = E[["scan_id", "base_scan", "condition", "patient_id", "set", "visit"]]
    return np.vstack([MA, MB]), pd.concat([A, Bm], ignore_index=True), radcols, volcols


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    checks = {}
    G = PB.g0()
    from g0 import models as GM
    sp = G.specs(G.ALP)[RAD]
    thr = PB.frozen_thresholds()[RAD]
    y, U = labels()
    Mc, meta, radcols, volcols = condition_matrix(G, sp)
    # R1: frozen final model reproduces the reported probabilities
    P = pd.read_csv(PRED)
    Pr = P[P.model == RAD][["scan_id", "condition", "p"]]
    pf = PB.frozen_model(RAD).predict_proba(Mc)[:, 1]
    chk = meta.assign(p_new=pf).merge(Pr, on=["scan_id", "condition"], how="outer", indicator=True)
    d1 = float(np.abs(chk.p_new - chk.p).max())
    checks["R1_final_model_reproduces_predictions_all_conditions"] = dict(rows=len(chk), unmatched=int((chk._merge != "both").sum()),
                                                                         max_abs_diff=d1)
    if d1 > 1e-12 or (chk._merge != "both").any():
        sys.exit(f"STOP R1: {checks}")
    sets = {"heldout": lambda X: X[X.set == "alptdg_heldout"],
            "ucsd": lambda X: X[(X.set == "ucsd") & X.patient_id.isin(U)],
            "pooled": lambda X: X[(X.set == "alptdg_heldout") | ((X.set == "ucsd") & X.patient_id.isin(U))]}
    Xf = meta.assign(p=pf)
    for coh, f in sets.items():                                           # R2
        r = point(*pair(f(Xf), y, "indep"), thr)
        got = (round(r["mean_abs_dp"] + 1e-12, 3), r["corrections"], r["new_errors"])
        if got != TABLE3[coh]:
            sys.exit(f"STOP R2 {coh}: {got} vs {TABLE3[coh]}")
    checks["R2_table3_radiomics_cells_reproduced"] = True
    # development (Gate 0 tables; the loader refuses held-out patients), as stage6_mac.g0
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    rc = [c for c in T["rad"].columns if "__" in c]
    vc = [c for c in T["vol"].columns if c not in G.META]
    if rc != radcols or vc != volcols:
        sys.exit("STOP: development and held-out feature columns differ")
    D = G.cohort_data(G.ALP, T, fold_of)
    Xr, Xv, age = G.features(D.scan_id, T, rc, vc)
    M = G.matrix(sp, Xr, Xv, age, None, 0)
    yd = D.idh_binary.to_numpy()
    O = pd.read_parquet(G0OOF).set_index("patient_id")
    preds, info = {}, []
    for k in range(5):
        t1 = time.time()
        tr, te = D.fold.to_numpy() != k, D.fold.to_numpy() == k
        p, inf = GM.fit_predict(sp["learner"], M[tr], yd[tr], np.vstack([M[te], Mc]), G.G["seed"], G.G["inner_cv_folds"],
                                G.G["tabpfn_max_features"], G.G["tabpfn_device"])
        dk = float(np.abs(p[:te.sum()] - O.loc[D.patient_id[te], RAD].to_numpy()).max())
        info.append(dict(fold=k, n_train=int(tr.sum()), n_mut_train=int(yd[tr].sum()), classifier=inf["classifier"],
                         best_params=str(inf["best_params"]), best_inner_auc=inf["best_inner_auc"],
                         max_abs_diff_vs_gate0_oof=dk, seconds=round(time.time() - t1, 1)))
        print(info[-1], flush=True)
        if dk > 1e-12:
            sys.exit(f"STOP R3 fold {k}: {dk}")
        preds[k] = p[te.sum():]
    checks["R3_fold_models_reproduce_gate0_oof"] = [dict(fold=i["fold"], max_abs_diff=i["max_abs_diff_vs_gate0_oof"]) for i in info]
    pd.DataFrame(info).to_csv(out / "p1b_fold_models.csv", index=False)
    units = {f"fold model {k}": preds[k] for k in range(5)}
    units["mean of the 5 fold models"] = np.mean([preds[k] for k in range(5)], axis=0)
    units["final single refit (as reported)"] = pf
    rows = []
    for u, p in units.items():
        X = meta.assign(p=p)
        for coh, f in sets.items():
            for src in ("indep", "auto"):
                rows.append(dict(model=RAD, unit=u, cohort=coh, mask_source=src, threshold=thr,
                                 **point(*pair(f(X), y, src), thr)))
    R = pd.DataFrame(rows)
    R.to_csv(out / "p1b_radiomics_folds_stability.csv", index=False, float_format="%.6f")
    checks["run_seconds"] = round(time.time() - t0, 1)
    (out / "p1b_checks.json").write_text(json.dumps(checks, indent=1, default=str))
    print(json.dumps(checks, indent=1, default=str))
    print(R[R.mask_source == "indep"].to_string())


if __name__ == "__main__":
    main(sys.argv[1])
