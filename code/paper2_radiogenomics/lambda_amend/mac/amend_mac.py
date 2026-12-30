"""Final stage, development part, on the Mac (PREREGISTRATION.md "Final stage (stage 6)", A1-A2, B2-B3, C(b)).
Gate 0 environment (~/venvs/gate0: PyRadiomics 3.1.0, scikit-learn 1.5.2, TabPFN) and the Gate 0 code, unchanged.
Development patients only (Gate 0 development tables; g0.gate0.load refuses any held-out / excluded patient).

  refit    radiomics+age__nested, volumetric+age__logreg, age_only refitted on all 189 (first examination) ->
           FINAL/final_models/*.joblib; Youden thresholds of the pooled out-of-fold development predictions ->
           FINAL/final_thresholds.json (radiomics/volumetric/age: Gate 0; arm A, arm C: Gates 1-2; robust: this stage)
  rq3rad   RQ3 masks (g12/rq3masks.py) of the 94 eligible patients from the expert and Stage 4 masks; Gate 0 feature
           extraction per condition; per outer fold the Gate 0 pipeline refitted on the other four folds (must
           reproduce the Gate 0 out-of-fold predictions) predicts the conditions -> FINAL/rq3_radiomics_predictions.csv
  xaivol   standardised coefficients of volumetric+age__logreg (all 189) with bootstrap CIs -> FINAL/xai_volumetric.csv
  report   FINAL/REPORT_AMEND_DEV.md (robust model, RQ3, XAI, thresholds)
Options: --roots <stage-6 run folders on the Mac> (report, refit), --jobs N."""
import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
G0RUN = Path(os.environ["G0_RUN"])
TABLES = G0RUN / "outputs" / "tables"
G0OOF = G0RUN / "outputs" / "gate0_TRUE" / "oof_UCSF-ALPTDG.parquet"
SPLIT = Path((G0RUN / "FINAL_SPLIT_PATH").read_text().strip())
G12 = H / "paper2_gate12_results" / "MERGED"                 # Gates 1-2 merged results (arm A, arm C out-of-fold)
S4 = H / "paper2_gate12_results" / "gate12_20261130_1451" / "run" / "masks"   # Stage 4 automatic masks (fetched)
SRC = os.environ.get("S6_SOURCE", "auto")                    # "auto" (eligible fold, Stage 4) | "indep" (amendment A)
if SRC == "indep":                                           # independent-model masks, all development examinations
    S4 = Path(os.environ["S6_INDEP_MASKS"])
SUF = "" if SRC == "auto" else "_indep"
INP = H / "paper2_amend_bundle" / "inputs"                  # development tables of the stage-6 lock
OUT = Path(os.environ.get("S6_FINAL", H / "paper2_amend_results" / "FINAL"))
MODELS = ["radiomics+age__nested", "volumetric+age__logreg", "age_only"]
RAD, VOL = "radiomics+age__nested", "volumetric+age__logreg"


def g0():
    from g0 import gate0 as G
    T, fold_of, checks, split_sha, man = G.load(TABLES, SPLIT)
    radcols = [c for c in T["rad"].columns if "__" in c]
    volcols = [c for c in T["vol"].columns if c not in G.META]
    D = G.cohort_data(G.ALP, T, fold_of)
    X = G.features(D.scan_id, T, radcols, volcols)
    return G, T, fold_of, D, X, radcols, volcols


def youden(y, p):
    from sklearn.metrics import roc_curve
    fpr, tpr, thr = roc_curve(y, p)
    return float(min(thr[int(np.argmax(tpr - fpr))], 1.0))


def deep_oof(variant, roots):
    """visit-1 out-of-fold P(IDH-mutant), mean over seeds: {patient_id: p} and folds"""
    fr = []
    for r in roots:
        for f in Path(r).glob(f"jobs/train__{variant}__true__f*_s*/oof_predictions.csv"):
            d = pd.read_csv(f)
            fr.append(d[d.visit == 1].assign(seed=f.parent.name[-1], p=d.p1 + d.p2)[["patient_id", "fold", "seed", "p"]])
    if not fr:
        return None
    D = pd.concat(fr).drop_duplicates(["patient_id", "seed"])     # a run finished twice: one copy (addendum item 5)
    n = D.seed.nunique()
    return D.groupby(["patient_id", "fold"]).p.mean().reset_index().assign(n_seeds=n)


# ----------------------------------------------------------------------------------------------------------- refit
def refit(a):
    import joblib
    from g0.models import _search, chosen_name, fingerprint
    G, T, fold_of, D, (Xr, Xv, age), *_ = g0()
    y = D.idh_binary.to_numpy()
    (OUT / "final_models").mkdir(parents=True, exist_ok=True)
    info = {}
    for m in MODELS:
        sp = G.specs(G.ALP)[m]
        X = G.matrix(sp, Xr, Xv, age, None, 0)
        t0 = time.time()
        gs = _search(sp["learner"], X, y, G.G["seed"], G.G["inner_cv_folds"], G.G["tabpfn_max_features"],
                     G.G["tabpfn_device"])
        est = gs.best_estimator_
        f = OUT / "final_models" / f"{m}.joblib"
        joblib.dump(est, f)
        info[m] = dict(n=len(y), n_mutant=int(y.sum()), classifier=chosen_name(est), best_inner_auc=float(gs.best_score_),
                       fingerprint=fingerprint(est), seconds=round(time.time() - t0, 1), file=f.name)
        print(m, info[m], flush=True)
    O = pd.read_parquet(G0OOF).merge(D[["patient_id", "idh_binary"]], on="patient_id")
    thr = {m: dict(threshold=youden(O.idh_binary, O[m]), source="Gate 0 pooled out-of-fold (n=189)") for m in MODELS}
    yb = dict(zip(D.patient_id, D.idh_binary))
    for v, roots in (("armA", [G12]), ("armC", [G12]), ("robust", a.roots)):
        W = deep_oof(v, roots)
        if W is None or len(W) != 189:
            thr[v] = dict(threshold=None, source=f"not available ({0 if W is None else len(W)} patients)")
            continue
        thr[v] = dict(threshold=youden(W.patient_id.map(yb), W.p), n_seeds=int(W.n_seeds.iloc[0]),
                      source="pooled out-of-fold development predictions, visit 1, mean over seeds (n=189)")
    (OUT / "final_models" / "refit_info.json").write_text(json.dumps(info, indent=1))
    (OUT / "final_thresholds.json").write_text(json.dumps(dict(written=time.strftime("%F %T"), thresholds=thr), indent=1))
    print(json.dumps(thr, indent=1))


# ----------------------------------------------------------------------------------------------------------- RQ3
def _cond_feats(scan, row, cdir, params):
    import nibabel as nib
    from g0.extract import one
    from radiogenomics.preprocess import parse_label_map, remap
    from g12.rq3masks import conditions
    from g0.common import DATA
    ex = nib.load(str(DATA / row["expert_mask"]))
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(row["label_map"]))
    au = np.rint(np.asanyarray(nib.load(str(S4 / scan / f"{SRC}.nii.gz")).dataobj)).astype(np.uint8)
    conds, summ = conditions(e, au)
    if SRC == "indep":                                       # same names as the deterministic deep-model pass
        conds = {("indep" if k == "auto" else k if k == "expert" else f"indep_{k}"): v for k, v in conds.items()}
    d = Path(cdir) / scan
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for name, m in conds.items():
        f = d / f"{name}.nii.gz"
        if not f.exists():
            img = nib.Nifti1Image(m.astype(np.uint8), ex.affine, ex.header)
            img.set_data_dtype(np.uint8)
            nib.save(img, str(f))
        r = one(dict(row, expert_mask=str(f)), params)
        out.append(dict(scan_id=scan, condition=name, vol=r["volumetric"], rad=r["pyradiomics"]))
    return out, dict(scan_id=scan, **summ)


def rq3rad(a):
    from g0.extract import RCFG
    import yaml
    G, T, fold_of, D, (Xr, Xv, age), radcols, volcols = g0()
    y = D.idh_binary.to_numpy()
    E = pd.read_csv(INP / "eligibility_dev.csv")
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    S = pd.read_csv(INP / "dev_scans.csv")
    S = S[S.patient_id.isin(E.patient_id)] if SRC == "auto" else S[S.visit.isin([1, 2])]
    if os.environ.get("S6_PATIENTS"):                       # rehearsal only: a subset of the eligible patients
        S = S[S.patient_id.isin(os.environ["S6_PATIENTS"].split(","))]
    else:
        assert SRC == "indep" or E.patient_id.nunique() == 94, "94 eligible patients expected"
    man = pd.read_csv(Path(os.environ["G0_BASE"]) / "inputs/datacheck/frozen/work/manifest.csv",
                      dtype={"patient_key": str}).set_index("scan_id")
    OUT.mkdir(parents=True, exist_ok=True)
    params = OUT / "pyradiomics_params.yaml"
    params.write_text(yaml.safe_dump(RCFG["pyradiomics"], sort_keys=False))
    feats, errs = [], []
    with ProcessPoolExecutor(a.jobs) as ex:
        futs = [ex.submit(_cond_feats, s, man.loc[s].to_dict() | {"scan_id": s}, str(OUT / f"rq3_masks{SUF}"), str(params))
                for s in S.scan_id]
        for i, f in enumerate(as_completed(futs), 1):
            o, e = f.result()
            feats += o
            errs.append(e)
            print(f"rq3 features {i}/{len(futs)}", flush=True)
    F = pd.DataFrame([dict(scan_id=x["scan_id"], condition=x["condition"], **x["rad"]) for x in feats])
    V = pd.DataFrame([dict(scan_id=x["scan_id"], condition=x["condition"], **x["vol"]) for x in feats])
    pd.DataFrame(errs).to_csv(OUT / f"rq3_errors_mac{SUF}.csv", index=False)
    C = F[["scan_id", "condition"]].merge(S[["scan_id", "patient_id", "visit", "fold"]], on="scan_id")
    C = C.merge(T["age"][["scan_id", "age"]], on="scan_id", how="left")
    Xr_c = F.reindex(columns=radcols).to_numpy(float)
    Xv_c = V.reindex(columns=volcols).to_numpy(float)
    ag_c = C.age.to_numpy(float)
    # expert condition vs the Gate 0 feature table (same code and settings: must be identical)
    ix = C.condition == "expert"
    ref = T["rad"].set_index("scan_id").reindex(C.scan_id[ix])[radcols].to_numpy(float)
    feat_diff = float(np.nanmax(np.abs(Xr_c[ix.to_numpy()] - ref))) if ix.any() else float("nan")
    from g0.models import fit_predict
    O = pd.read_parquet(G0OOF).set_index("patient_id")
    rows, repro = [], []
    for m in (RAD, VOL):
        sp = G.specs(G.ALP)[m]
        M = G.matrix(sp, Xr, Xv, age, None, 0)
        Mc = G.matrix(sp, Xr_c, Xv_c, ag_c, None, 0)
        for k in range(5):
            tr, te = D.fold.to_numpy() != k, D.fold.to_numpy() == k
            ck = (C.fold == k).to_numpy()
            p, _ = fit_predict(sp["learner"], M[tr], y[tr], np.vstack([M[te], Mc[ck]]), G.G["seed"],
                               G.G["inner_cv_folds"], G.G["tabpfn_max_features"], G.G["tabpfn_device"])
            d = np.abs(p[:te.sum()] - O.loc[D.patient_id[te], m].to_numpy())
            repro.append(dict(model=m, fold=k, max_abs_diff_vs_gate0=float(d.max())))
            rows.append(C[ck].assign(model=m, p_mut=p[te.sum():]))
            print(m, "fold", k, "reproduces Gate 0 to", float(d.max()), flush=True)
    pd.concat(rows).to_csv(OUT / f"rq3_radiomics_predictions{SUF}.csv", index=False)
    pd.DataFrame(repro).assign(expert_feature_max_abs_diff=feat_diff).to_csv(OUT / f"rq3_radiomics_checks{SUF}.csv", index=False)


# ----------------------------------------------------------------------------------------------------------- XAI
class _Coefs:
    """standardised coefficients of the fitted pipeline by feature name (after imputation with missing indicators,
    variance and correlation filters, scaling); a feature dropped by the pipeline is absent (= 0)"""

    def __init__(self, learner, names, seed, folds):
        self.learner, self.names, self.seed, self.folds = learner, list(names), seed, folds

    def __call__(self, Xs, ys):
        from g0.models import _search
        est = _search(self.learner, Xs, ys, self.seed, self.folds, 100, "cpu").best_estimator_
        n = np.asarray(est.named_steps["impute"].get_feature_names_out(self.names))
        n = n[est.named_steps["var"].get_support()]
        n = n[est.named_steps["corr"].keep_]
        return dict(zip(n, est.named_steps["clf"].coef_.ravel().tolist()))


def xaivol(a):
    from g0.models import _search
    G, T, fold_of, D, (Xr, Xv, age), radcols, volcols = g0()
    y = D.idh_binary.to_numpy()
    sp = G.specs(G.ALP)[VOL]
    X = G.matrix(sp, Xr, Xv, age, None, 0)
    names = volcols + ["age"]

    coefs = _Coefs(sp["learner"], names, G.G["seed"], G.G["inner_cv_folds"])

    from g12.stats import boot_idx
    full = coefs(X, y)
    idx = boot_idx(y, 2000, 2026)
    with ProcessPoolExecutor(a.jobs) as ex:
        boots = list(ex.map(coefs, [X[i] for i in idx], [y[i] for i in idx], chunksize=20))
    feats = sorted(set(full) | {k for b in boots for k in b})
    B = np.array([[b.get(f, 0.0) for f in feats] for b in boots])
    R = pd.DataFrame(dict(feature=feats, coef_std=[full.get(f, 0.0) for f in feats], ci_low=np.percentile(B, 2.5, 0),
                          ci_high=np.percentile(B, 97.5, 0), selected_fraction=(B != 0).mean(0)))
    OUT.mkdir(parents=True, exist_ok=True)
    R.sort_values("coef_std", key=np.abs, ascending=False).to_csv(OUT / "xai_volumetric.csv", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["refit", "rq3rad", "xaivol", "report"])
    ap.add_argument("--roots", nargs="*", default=[])
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    if a.what == "report":
        from report_amend import report
        report(a.roots, OUT)
    else:
        globals()[a.what](a)
