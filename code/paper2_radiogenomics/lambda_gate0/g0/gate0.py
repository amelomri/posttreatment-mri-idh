"""Gate 0 of protocol v6 as approved (configs/gate0.yaml; PREREGISTRATION.md "Gate 0 criteria, protocol v6").

  python -m g0.gate0 --selftest          automatic separation / leakage checks, permuted labels only (Part A)
  python -m g0.gate0 --mode shuffled     the complete Gate 0 on 3 permutations of the IDH labels (Part A, step 7)
  python -m g0.gate0 --mode true         PART B, the real Gate 0 (Mac). Refused unless GATE0_APPROVED=yes and the lock
                                         file (mac/4_prereg_freeze.sh) matches PREREGISTRATION.md, its frozen copy, the
                                         code, the split and the feature tables. Runs once (refuses an existing output).
  python -m g0.gate0 --verify-lock       Part B pre-check only: the lock matches (reads no label, fits nothing)
Options: --tables, --split, --out, --jobs, --eligibility (encoder eligibility per patient of the final split).
G0_QUICK=1 (local test only): 1-2 values per grid, 200 bootstrap resamples.

Primary: binary IDH, first post-treatment examination, ALPTDG development folds, expert masks, pooled out-of-fold
predictions over the 5 outer folds. Age only (logistic regression) vs radiomics plus age (one nested pipeline choosing
the classifier, features and hyperparameters inside the training folds). Criterion: 95% patient-level bootstrap CI
(2000) of the paired AUROC difference above zero; otherwise "criterion not met; review with the supervisors".
Separation rule: for each outer fold every fitted step (imputation, scaling, feature removal / selection, tuning,
classifier choice, stable-feature set, threshold) is fitted on the other four folds only; the threshold of an outer
fold comes from an inner cross-validation run entirely within the other four folds (never from the original
out-of-fold predictions). Every fit records its training patients and the run stops if one belongs to the outer fold;
the self-test checks that the fingerprint of every fitted object is unchanged when the outer fold is replaced.
Also: radiomics only, each classifier separately (descriptive), volumetric plus age, stable radiomics plus age;
encoder-eligible out-of-fold predictions. RQ1: PDGM development folds and the development pre/post pairs (both
examinations, post-treatment and PDGM-trained classifiers; descriptive). Exploratory (after the primary): 1p/19q within
IDH-mutant ALPTDG development patients. Sensitivity: measured labels only; time since surgery strata.
Label discipline: the true labels are read only to be permuted unless --mode true passes every lock check."""
import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .common import (ALP, FROZEN, INPUTS, JOBS, PDGM, PROJECT, RUN, cfg, code_sha256, md_table, now, out, read_json,
                     sha256, split_dir, write_md)
from . import stats as S
from .models import fit_predict

G = cfg("gate0.yaml")
if os.environ.get("G0_QUICK") == "1":                    # local test only (never with --mode true)
    G["bootstrap"] = 200
META = {"patient_id", "scan_id", "timepoint", "cohort", "split", "first_exam", "pyradiomics_version", "config_hash"}
TABLES = {"rad": "pyradiomics_dev", "vol": "volumetric_dev", "age": "age_dev", "strata": "strata_dev",
          "lab": "labels_dev"}
PM, REF = G["primary"]["model"], G["primary"]["reference"]
THR_MODELS = G["thresholds"]["models"]


class SeparationError(SystemExit):
    pass


# ------------------------------------------------------------------------------------------------ inputs
def load(tables, sdir):
    """development tables only; refuses any held-out / excluded patient"""
    sp = read_json(sdir / "splits.json")
    held = set(sp["heldout"])
    fold_of = {p: k for k, f in enumerate(sp["folds"]) for p in f}
    allp = [p for f in sp["folds"] for p in f]
    checks = {"no_patient_in_two_folds": len(allp) == len(set(allp)),
              "no_heldout_patient_in_a_fold": not (set(allp) & held)}
    man = pd.read_csv(sdir / "manifest.csv", dtype={"patient_key": str})
    held_scans = set(man[man.patient_id.isin(held)].scan_id)
    fin = out("split/FINAL.json")
    linked = set()
    if fin.exists():
        f = read_json(fin)
        checks["split_is_the_frozen_final_split"] = f["splits_json_sha256"] == sha256(sdir / "splits.json")
        linked = {f"{PDGM}__{k.split(':', 1)[1]}" for k in f["pdgm_linked_to_heldout_alptdg"]}
    T = {n: pd.read_parquet(tables / f"{f}.parquet") for n, f in TABLES.items()}
    for n, df in T.items():
        checks[f"{n}: no held-out patient"] = not (set(df.patient_id) & held)
        checks[f"{n}: development patients only"] = set(df.patient_id) <= set(fold_of)
        if "scan_id" in df:
            checks[f"{n}: no held-out scan"] = not (set(df.scan_id) & held_scans)
            checks[f"{n}: no PDGM scan linked to a held-out ALPTDG patient"] = not (set(df.scan_id) & linked)
        if "cohort" in df:
            checks[f"{n}: ALPTDG / PDGM only (no UCSD-PTGBM)"] = set(df.cohort) <= {ALP, PDGM}
    bad = [k for k, v in checks.items() if not v]
    if bad:
        raise SystemExit(f"input checks failed: {bad}")
    return T, fold_of, checks, sha256(sdir / "splits.json"), man


def cohort_data(cohort, T, fold_of):
    rad, lab = T["rad"], T["lab"]
    lab = lab[lab.idh_binary >= 0]
    r = rad[(rad.cohort == cohort) & rad.first_exam & rad.patient_id.isin(lab.patient_id)]
    assert r.patient_id.is_unique, f"{cohort}: several first examinations for one patient"
    D = r[["patient_id", "scan_id"]].merge(lab[["patient_id", "idh_binary", "idh_provenance", "codel",
                                                "codel_provenance"]], on="patient_id") \
        .merge(T["age"][["scan_id", "age"]], on="scan_id", how="left") \
        .merge(T["strata"][["scan_id", "since_surgery_days"]], on="scan_id", how="left")
    D["fold"] = D.patient_id.map(fold_of)
    return D.reset_index(drop=True)


def features(scan_ids, T, radcols, volcols, cavity_absent=False):
    """feature matrices of the given scans, columns aligned over both cohorts"""
    R = T["rad"].set_index("scan_id").reindex(scan_ids)[radcols].copy()
    if cavity_absent:                                    # pre-operative examination: no resection cavity
        rc = [c for c in radcols if c.startswith("RC__") and c not in ("RC__absent",)]
        R[rc] = np.nan
        if "RC__absent" in R:
            R["RC__absent"] = 1.0
        if "RC__voxels" in R:
            R["RC__voxels"] = 0.0
    V = T["vol"].set_index("scan_id").reindex(scan_ids)[volcols]
    age = T["age"].set_index("scan_id").reindex(scan_ids)["age"].to_numpy(float)
    return R.to_numpy(float), V.to_numpy(float), age


def icc_sets(T, fold_of, radcols, thr):
    """per outer fold k: radiomics columns with ICC(2,1) > thr between the two earliest post-treatment visits of the
    ALPTDG patients of the training folds (k excluded). Label-free."""
    rad = T["rad"][T["rad"].cohort == ALP].merge(T["strata"][["scan_id", "since_surgery_days"]], on="scan_id", how="left")
    rad = rad.assign(tp=pd.to_numeric(rad.timepoint, errors="coerce")).sort_values(["patient_id", "since_surgery_days", "tp"])
    two = rad.groupby("patient_id").filter(lambda g: len(g) >= 2).groupby("patient_id").head(2)
    v1, v2 = two.groupby("patient_id").nth(0), two.groupby("patient_id").nth(1)
    v1, v2 = v1.set_index("patient_id"), v2.set_index("patient_id")
    out_ = {}
    for k in range(5):
        pts = [p for p in v1.index if fold_of.get(p) is not None and fold_of[p] != k]
        icc = S.icc21(v1.loc[pts, radcols].to_numpy(float), v2.loc[pts, radcols].to_numpy(float))
        out_[k] = dict(cols=np.where(icc > thr)[0], n_patients=len(pts), patients=set(pts))
    return out_


# ------------------------------------------------------------------------------------------------ models
def specs(cohort):
    m = {k: dict(v) for k, v in G["models_alptdg"].items()}
    if cohort == PDGM:
        m = {k: v for k, v in m.items() if k in G["models_pdgm"]}
    return m


def tabpfn_ok():
    if os.environ.get("G0_NO_TABPFN") == "1":
        return False, "disabled (G0_NO_TABPFN=1)"
    try:
        from tabpfn import TabPFNClassifier
        X = np.random.default_rng(0).normal(size=(40, 3))
        TabPFNClassifier(device=G["tabpfn_device"]).fit(X, (X[:, 0] > 0).astype(int)).predict_proba(X[:2])
        return True, "ok"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def matrix(spec, Xrad, Xvol, age, stable, k):
    parts = []
    if spec["features"] == "radiomics":
        parts.append(Xrad)
    elif spec["features"] == "stable_radiomics":
        parts.append(Xrad[:, stable[k]["cols"]])
    elif spec["features"] == "volumetric":
        parts.append(Xvol)
    if spec["age"]:
        parts.append(age[:, None])
    return np.hstack(parts)


def _init():
    os.environ["OMP_NUM_THREADS"] = "1"
    try:
        import torch
        torch.set_num_threads(1)
    except Exception:  # noqa: BLE001
        pass


def _task(a):
    key, learner, Xtr, ytr, ids_tr, Xte, seed = a
    t0 = time.time()
    p, info = fit_predict(learner, Xtr, ytr, Xte, seed, G["inner_cv_folds"], G["tabpfn_max_features"],
                          G["tabpfn_device"])
    seen = hashlib.sha256("\n".join(sorted(map(str, ids_tr))).encode()).hexdigest()[:16]
    return key, np.asarray(p, dtype=np.float64), info, time.time() - t0, list(ids_tr), seen


def run_models(D, X, y, stable, models, jobs, seed, extra=None, thr_models=(), only_folds=None):
    """For every model and outer fold k: the pipeline fitted on the other four folds predicts fold k (pooled = out-of-
    fold predictions). For the threshold models also the inner cross-validation of each outer fold: for each other fold
    j, fitted on the three remaining folds, predicts fold j (inner predictions = all of fold k's training rows).
    extra = optional rows of other examinations (+ 'fold', 'patient_id'), scored by the outer model of their fold.
    Every fit records the patients it was given; the run stops if one belongs to its outer fold (audit).
    Returns oof, extra predictions, inner predictions {(model, k): array over the training rows}, runtime, info, audit."""
    Xrad, Xvol, age = X
    folds = D.fold.to_numpy()
    ids = D.patient_id.to_numpy()
    K = sorted(set(folds)) if only_folds is None else list(only_folds)
    tasks = []
    for name, sp in models.items():
        for k in K:
            M = matrix(sp, Xrad, Xvol, age, stable, k)
            tr, te = np.where(folds != k)[0], np.where(folds == k)[0]
            Xte = M[te]
            if extra is not None:
                ek = np.where(extra["fold"] == k)[0]
                Xte = np.vstack([Xte, matrix(sp, extra["Xrad"], extra["Xvol"], extra["age"], stable, k)[ek]])
            tasks.append((("outer", name, k, -1), sp["learner"], M[tr], y[tr], ids[tr], Xte, seed))
            if name in thr_models:
                for j in sorted(set(folds) - {k}):
                    itr, ite = np.where((folds != k) & (folds != j))[0], np.where(folds == j)[0]
                    tasks.append((("inner", name, k, j), sp["learner"], M[itr], y[itr], ids[itr], M[ite], seed))
    tasks.sort(key=lambda t: t[1] != "nested")                 # the long ones first
    with ProcessPoolExecutor(jobs, initializer=_init) as ex:
        res = list(ex.map(_task, tasks, chunksize=1))
    oof = pd.DataFrame({"patient_id": ids, "fold": folds})
    ext = pd.DataFrame({"patient_id": extra["patient_id"], "fold": extra["fold"]}) if extra is not None else None
    inner, rt, info, audit = {}, {}, [], []
    for (kind, name, k, j), p, inf, sec, seen_ids, seen_hash in res:
        outer_test = set(ids[folds == k])
        overlap = set(seen_ids) & outer_test
        ex_overlap = set()
        if kind == "outer":
            te = np.where(folds == k)[0]
            oof.loc[te, name] = p[:len(te)]
            if ext is not None:
                ek = np.where(extra["fold"] == k)[0]
                ext.loc[ek, name] = p[len(te):]
                ex_overlap = set(extra["patient_id"][ek]) & set(seen_ids)
        else:
            q = inner.setdefault((name, k), np.full(len(ids), np.nan))
            q[folds == j] = p
            if j == k:
                overlap |= {"inner test fold = outer fold"}
        stab_overlap = set()
        if models[name]["features"] == "stable_radiomics":
            stab_overlap = stable[k]["patients"] & outer_test
        audit.append(dict(kind=kind, model=name, outer_fold=k, inner_fold=str(j) if j >= 0 else "-", n_fit=len(seen_ids),
                          fit_patients_hash=seen_hash, fit_patients_in_outer_fold=len(overlap),
                          scored_extra_patients_in_fit=len(ex_overlap), stable_set_patients_in_outer_fold=len(stab_overlap),
                          fingerprint=inf.get("fingerprint", "")))
        rt[name] = rt.get(name, 0) + sec
        info.append(dict(kind=kind, model=name, fold=k, inner_fold=j, seconds=round(sec, 1),
                         **{k2: str(v) for k2, v in inf.items()}))
    A = pd.DataFrame(audit)
    bad = A[(A.fit_patients_in_outer_fold > 0) | (A.scored_extra_patients_in_fit > 0) |
            (A.stable_set_patients_in_outer_fold > 0)]
    if len(bad):
        raise SeparationError(f"SEPARATION CHECK FAILED: a fitted object saw its outer fold:\n{bad.to_string()}")
    inner = {key: v[folds != key[1]] for key, v in inner.items()}       # the training rows of outer fold k
    return oof, ext, inner, [dict(model=k, seconds=round(v, 1)) for k, v in rt.items()], info, A


# ------------------------------------------------------------------------------------------------ statistics
def youden(y, p):
    from sklearn.metrics import roc_curve
    ok = ~np.isnan(p)
    y, p = y[ok], p[ok]
    if len(set(y)) < 2:
        return np.nan
    fpr, tpr, thr = roc_curve(y, p)
    i = int(np.argmax(tpr - fpr))
    return float(min(thr[i], 1.0))


def thresholds(D, y, oof, inner, models, idx):
    """outer fold k: Youden threshold on the INNER cross-validation predictions of the other four folds (never the
    five-fold out-of-fold predictions); pooled sensitivity / specificity with bootstrap CI. Final-test threshold =
    Youden on all pooled out-of-fold development predictions (recorded, frozen for stage 6)."""
    folds = D.fold.to_numpy()
    rows = []
    for m in models:
        if m not in oof or not all((m, k) in inner for k in range(5)):
            continue
        p = oof[m].to_numpy(float)
        pred = np.zeros(len(y), int)
        per = {}
        for k in range(5):
            tr, te = folds != k, folds == k
            t = youden(y[tr], inner[(m, k)])
            per[k] = t
            pred[te] = (p[te] >= t).astype(int)
        sens = lambda i: ((pred[i] == 1) & (y[i] == 1)).sum() / max((y[i] == 1).sum(), 1)  # noqa: E731
        spec = lambda i: ((pred[i] == 0) & (y[i] == 0)).sum() / max((y[i] == 0).sum(), 1)  # noqa: E731
        allr = np.arange(len(y))
        slo, shi = S.ci([sens(i) for i in idx])
        plo, phi = S.ci([spec(i) for i in idx])
        rows.append(dict(model=m, sensitivity=sens(allr), sens_ci_low=slo, sens_ci_high=shi, specificity=spec(allr),
                         spec_ci_low=plo, spec_ci_high=phi, balanced_accuracy=(sens(allr) + spec(allr)) / 2,
                         **{f"threshold_fold{k}": v for k, v in per.items()},
                         final_test_threshold_youden_pooled_oof=youden(y, p)))
    return pd.DataFrame(rows)


def evaluate(D, y, oof, models, idx, cohort, ref=REF):
    rows = []
    folds = D.fold.to_numpy()
    for m in models:
        if m not in oof:
            continue
        p = oof[m].to_numpy(float)
        lo, hi = S.boot_auc(y, p, idx)
        pf = [S.auc(y[folds == k], p[folds == k]) for k in range(5)]
        r = dict(cohort=cohort, model=m, role=G["models_alptdg"].get(m, {}).get("role", ""), n=len(y),
                 n_positive=int(y.sum()), n_negative=int((y == 0).sum()), auc=S.auc(y, p), ci_low=lo, ci_high=hi,
                 per_fold_mean=np.nanmean(pf), per_fold_sd=np.nanstd(pf))
        if m != ref and ref in oof:
            q = oof[ref].to_numpy(float)
            dlo, dhi = S.boot_diff(y, p, q, idx)
            r.update(diff_vs_age=S.auc(y, p) - S.auc(y, q), diff_ci_low=dlo, diff_ci_high=dhi,
                     delong_p=S.delong(y, p, q)[2])
        rows.append(r)
    return pd.DataFrame(rows)


def rq1(DA, yA, oA, DP, yP, oP, models, B, seed):
    """AUROC PDGM - AUROC ALPTDG; joint bootstrap over the patients of both cohorts (a linked patient is one unit).
    Descriptive: different patients, IDH proportions and selection; cannot isolate the effect of treatment."""
    U = sorted(set(DA.patient_id) | set(DP.patient_id))
    pos = {p: i for i, p in enumerate(U)}
    ia, ip = DA.patient_id.map(pos).to_numpy(), DP.patient_id.map(pos).to_numpy()
    rng = np.random.default_rng(seed)
    draws = [np.bincount(rng.integers(0, len(U), len(U)), minlength=len(U)) for _ in range(B)]
    rows = []
    for m in models:
        if m not in oA or m not in oP:
            continue
        pa, pp = oA[m].to_numpy(float), oP[m].to_numpy(float)
        d = []
        for c in draws:
            ra, rp = np.repeat(np.arange(len(ia)), c[ia]), np.repeat(np.arange(len(ip)), c[ip])
            d.append(S.auc(yP[rp], pp[rp]) - S.auc(yA[ra], pa[ra]))
        lo, hi = S.ci(d)
        rows.append(dict(model=m, auc_pdgm=S.auc(yP, pp), auc_alptdg=S.auc(yA, pa),
                         diff_pdgm_minus_alptdg=S.auc(yP, pp) - S.auc(yA, pa), ci_low=lo, ci_high=hi))
    return pd.DataFrame(rows)


def pair_tables(pairs_df):
    """descriptive summary of the within-patient change (post - pre)"""
    rows = []
    for clf, a, b in (("post-treatment classifier (ALPTDG)", "p_post_alptdg_model", "p_pre_alptdg_model"),
                      ("PDGM-trained classifier (sensitivity)", "p_post_pdgm_model", "p_pre_pdgm_model")):
        for grp, g in [("all", pairs_df)] + [(f"IDH {'mutant' if v == 1 else 'wildtype'} (label used)",
                                               pairs_df[pairs_df.y_used == v]) for v in (1, 0)]:
            if len(g) == 0 or a not in g:
                continue
            d = (g[a] - g[b]).to_numpy(float)
            rows.append(dict(classifier=clf, patients=grp, n=len(g), mean_pre=g[b].mean(), mean_post=g[a].mean(),
                             mean_change_post_minus_pre=np.nanmean(d), sd_change=np.nanstd(d),
                             mean_abs_change=np.nanmean(np.abs(d))))
    return pd.DataFrame(rows)


# ------------------------------------------------------------------------------------------------ lock and labels
def lock_path():
    return Path(os.environ.get("G0_LOCK", RUN / "gate0_lock.json"))


def verify_lock(split_sha, tables):
    """Part B: PREREGISTRATION.md, its frozen dated copy, the code, the split and the tables must match the lock"""
    if os.environ.get("GATE0_APPROVED") != "yes":
        raise SystemExit("--mode true refused: GATE0_APPROVED=yes is required (Part A passed, criteria frozen)")
    lp = lock_path()
    if not lp.exists():
        raise SystemExit(f"--mode true refused: no lock file {lp} (run mac/4_prereg_freeze.sh first)")
    L = read_json(lp)
    prereg = Path(os.environ.get("G0_PREREG", PROJECT / "PREREGISTRATION.md"))
    got = dict(prereg_sha256=sha256(prereg), code_sha256=code_sha256(), split_sha256=split_sha,
               tables={f.name: sha256(f) for f in sorted(tables.glob("*_dev.parquet"))})
    bad = [k for k in ("prereg_sha256", "code_sha256", "split_sha256", "tables") if got[k] != L.get(k)]
    txt = prereg.read_text()
    if split_sha not in txt:
        bad.append("split SHA-256 not written in PREREGISTRATION.md")
    if "Date fixed: ____" in txt or "[[" in txt:
        bad.append("PREREGISTRATION.md not filled in (date / placeholders)")
    fz = Path(L.get("frozen_copy", ""))                    # no git: the frozen, dated copy replaces the commit
    if not fz.is_file():
        bad.append(f"frozen copy of PREREGISTRATION.md missing: {fz}")
    else:
        if sha256(fz) != L.get("frozen_sha256"):
            bad.append("the frozen copy of PREREGISTRATION.md was changed after the freeze")
        if sha256(fz) != got["prereg_sha256"]:
            bad.append("PREREGISTRATION.md differs from its frozen copy")
    if L.get("code_snapshot") and (not Path(L["code_snapshot"]).is_file() or
                                   sha256(L["code_snapshot"]) != L.get("code_snapshot_sha256")):
        bad.append("code snapshot missing or changed")
    if bad:
        raise SystemExit(f"--mode true refused: mismatch with the lock {lp}: {bad}")
    return L, got


def labels(mode, D, seed=None):
    y_true = D.idh_binary.to_numpy().astype(int)
    if mode == "true":
        return y_true                                     # only reached after verify_lock
    return np.random.default_rng(seed).permutation(y_true)   # shuffled / selftest: never the true order


def codel_population(mode, DA, seed=None):
    """exploratory 1p/19q: IDH-mutant development patients with 1p/19q known (true mode). Shuffled mode: a random
    sample of development patients of the same size with permuted pseudo-labels and provenance (no genotype enters)."""
    known = DA[(DA.idh_binary == 1) & DA.codel.isin(["codeleted", "intact"])]
    yk = (known.codel == "codeleted").to_numpy().astype(int)
    prov = known.codel_provenance.fillna("missing").to_numpy()
    if mode == "true":
        return known.reset_index(drop=True), yk, prov
    rng = np.random.default_rng(seed)
    Dc = DA.iloc[np.sort(rng.choice(len(DA), size=len(known), replace=False))].reset_index(drop=True)
    return Dc, rng.permutation(yk), rng.permutation(prov)


def encoder_eligible(man, eligibility):
    """patient_id (current split) -> encoder-eligible. From the given per-patient table if it has the current IDs,
    else inherited from the 2026-11-27 table through the identifiers (a separated part keeps its old patient's value)"""
    if eligibility and Path(eligibility).exists():
        e = pd.read_csv(eligibility)
        return dict(zip(e.patient_id, e.encoder_eligible.astype(bool))), str(eligibility)
    src = INPUTS / "datacheck/patients_appendix_b.csv"
    e = pd.read_csv(src)
    e1 = dict(zip(e.patient_id, e.encoder_eligible.astype(bool)))
    m1 = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    k2old = dict(zip(m1.cohort + ":" + m1.patient_key, m1.patient_id))
    res = {}
    for pid, g in man.groupby("patient_id"):
        olds = {k2old.get(k) for k in g.cohort + ":" + g.patient_key}
        res[pid] = all(e1.get(o, False) for o in olds)
    return res, f"{src} (inherited through the identifiers)"


# ------------------------------------------------------------------------------------------------ one complete run
def gate0_run(mode, seed_perm, T, fold_of, man, split_sha, jobs, odir, eligibility=None, lock=None):
    odir.mkdir(parents=True, exist_ok=True)
    B, seed = G["bootstrap"], G["seed"]
    t_start = now()
    radcols = [c for c in T["rad"].columns if "__" in c]
    volcols = [c for c in T["vol"].columns if c not in META]
    stable = icc_sets(T, fold_of, radcols, G["icc_threshold"])
    DA = cohort_data(ALP, T, fold_of)
    DP = cohort_data(PDGM, T, fold_of) if (T["rad"].cohort == PDGM).any() else None
    XA = features(DA.scan_id, T, radcols, volcols)
    yA = labels(mode, DA, seed=None if seed_perm is None else seed_perm * 100)
    # verified pre/post pairs only: PDGM + ALPTDG linked by the providers' mapping sheet (cohort_group "both").
    # Patients joined only by a duplicate-check / clinical link ("both_suspected") share a fold but are not pairs
    # (PREREGISTRATION, E3). Fix of 2026-11-30: the Gate 0 run of 00:12 used every patient with examinations in both
    # cohorts (51 = 46 verified + 5 suspected).
    verified = set(T["lab"].loc[T["lab"].cohort_group == "both", "patient_id"])
    pair_ids = sorted(set(DA.patient_id) & set(DP.patient_id) & verified) if DP is not None else []
    runtime, infos, audits, res = [], [], [], {}
    # ALPTDG (+ the pre-operative examinations of the development pairs, scored by the post-treatment fold models)
    extra = None
    if pair_ids:
        pp = DP.set_index("patient_id").loc[pair_ids]
        Xr, Xv, ag = features(pp.scan_id, T, radcols, volcols, cavity_absent=True)
        extra = dict(patient_id=np.array(pair_ids), fold=pp.fold.to_numpy(), Xrad=Xr, Xvol=Xv, age=ag)
    mA = specs(ALP)
    t0 = time.time()
    oA, eA, innA, rt, info, au = run_models(DA, XA, yA, stable, mA, jobs, seed, extra, THR_MODELS)
    oA["y_used"] = yA
    oA.to_parquet(odir / f"oof_{ALP}.parquet", index=False)
    runtime += [dict(cohort=ALP, **r) for r in rt]
    infos += [dict(cohort=ALP, **i) for i in info]
    audits.append(au.assign(cohort=ALP, analysis="primary"))
    idxA = S.boot_idx(len(yA), B, seed, yA)
    res[ALP] = evaluate(DA, yA, oA, mA, idxA, ALP)
    thr = [thresholds(DA, yA, oA, innA, THR_MODELS, idxA).assign(cohort=ALP)]
    print(f"  {ALP}: {len(mA)} models in {(time.time() - t0) / 60:.1f} min", flush=True)
    # PDGM (+ the post-treatment examinations of the pairs, scored by the PDGM fold models)
    R1 = PR = PS = pd.DataFrame()
    if DP is not None:
        XP = features(DP.scan_id, T, radcols, volcols)
        yP = labels(mode, DP, seed=None if seed_perm is None else seed_perm * 100 + 1)
        extraP = None
        if pair_ids:
            aa = DA.set_index("patient_id").loc[pair_ids]
            Xr, Xv, ag = features(aa.scan_id, T, radcols, volcols)
            extraP = dict(patient_id=np.array(pair_ids), fold=aa.fold.to_numpy(), Xrad=Xr, Xvol=Xv, age=ag)
        mP = specs(PDGM)
        t0 = time.time()
        oP, eP, innP, rt, info, au = run_models(DP, XP, yP, stable, mP, jobs, seed, extraP, THR_MODELS)
        oP["y_used"] = yP
        oP.to_parquet(odir / f"oof_{PDGM}.parquet", index=False)
        runtime += [dict(cohort=PDGM, **r) for r in rt]
        infos += [dict(cohort=PDGM, **i) for i in info]
        audits.append(au.assign(cohort=PDGM, analysis="RQ1"))
        idxP = S.boot_idx(len(yP), B, seed, yP)
        res[PDGM] = evaluate(DP, yP, oP, mP, idxP, PDGM)
        thr.append(thresholds(DP, yP, oP, innP, THR_MODELS, idxP).assign(cohort=PDGM))
        print(f"  {PDGM}: {len(mP)} models in {(time.time() - t0) / 60:.1f} min", flush=True)
        R1 = rq1(DA, yA, oA, DP, yP, oP, G["models_pdgm"], B, seed)
        if pair_ids:
            pc = G["pairs"]["classifier"]
            a_ = oA.set_index("patient_id").loc[pair_ids]
            p_ = oP.set_index("patient_id").loc[pair_ids]
            PR = pd.DataFrame({"patient_id": pair_ids, "fold": a_.fold.to_numpy(), "y_used": a_.y_used.to_numpy(),
                               "p_post_alptdg_model": a_[pc].to_numpy(),
                               "p_pre_alptdg_model": eA.set_index("patient_id").loc[pair_ids, pc].to_numpy(),
                               "p_pre_pdgm_model": p_[pc].to_numpy(),
                               "p_post_pdgm_model": eP.set_index("patient_id").loc[pair_ids, pc].to_numpy()})
            PR.to_csv(odir / "pairs_development.csv", index=False)
            PS = pair_tables(PR)
            PS.to_csv(odir / "pairs_summary.csv", index=False)
    M = pd.concat(res.values())
    M.to_csv(odir / "metrics.csv", index=False)
    TH = pd.concat(thr)
    TH.to_csv(odir / "thresholds.csv", index=False)
    R1.to_csv(odir / "rq1.csv", index=False)
    FI = pd.DataFrame(infos)
    FI.to_csv(odir / "fits.csv", index=False)
    outer = FI[(FI.kind == "outer") & FI.model.str.endswith("__nested")]
    chosen = outer.groupby(["cohort", "model"]).classifier.apply(
        lambda s: ", ".join(f"{k} {v}" for k, v in s.value_counts().items())).reset_index() if len(outer) else pd.DataFrame()
    # encoder-eligible development patients (out-of-fold predictions; descriptive)
    elig, esrc = encoder_eligible(man, eligibility)
    E = oA[oA.patient_id.map(elig).fillna(False).astype(bool)][["patient_id", "fold", "y_used", REF, PM]]
    E.to_csv(odir / "oof_encoder_eligible.csv", index=False)
    ER = pd.DataFrame()
    if len(E) and E.y_used.nunique() == 2:
        ye = E.y_used.to_numpy()
        ie = S.boot_idx(len(ye), B, seed, ye)
        ER = pd.DataFrame([dict(model=m, n=len(E), n_mutant=int(ye.sum()), auc=S.auc(ye, E[m].to_numpy()),
                                ci=str(tuple(round(x, 3) for x in S.boot_auc(ye, E[m].to_numpy(), ie))))
                           for m in (REF, PM)])
    # sensitivity: measured labels only (refit), time since surgery strata (main OOF)
    keep = (DA.idh_provenance == "measured").to_numpy()
    sens = []
    sm = {k: mA[k] for k in G["sensitivity"]["measured_labels_only"] if k in mA}
    if keep.sum() < len(DA) and sm:
        Dm = DA[keep].reset_index(drop=True)
        om, _, _, rt, info, au = run_models(Dm, tuple(x[keep] for x in XA), yA[keep], stable, sm, jobs, seed)
        audits.append(au.assign(cohort=ALP, analysis="measured IDH labels only"))
        Em = evaluate(Dm, yA[keep], om, sm, S.boot_idx(int(keep.sum()), B, seed, yA[keep]), ALP)
        sens.append(Em.assign(analysis=f"measured labels only (n={keep.sum()}, {len(DA) - keep.sum()} inferred removed)"))
    med = np.nanmedian(DA.since_surgery_days)
    for lab_, msk in ((f"time since surgery <= median ({med:.0f} d)", DA.since_surgery_days <= med),
                      (f"time since surgery > median ({med:.0f} d)", DA.since_surgery_days > med)):
        msk = msk.to_numpy()
        for m in (REF, PM):
            if m in oA and msk.sum() > 5:
                sens.append(pd.DataFrame([dict(cohort=ALP, model=m, n=int(msk.sum()), n_positive=int(yA[msk].sum()),
                                               auc=S.auc(yA[msk], oA[m].to_numpy()[msk]),
                                               analysis=lab_ + " (descriptive)")]))
    SE = pd.concat(sens) if sens else pd.DataFrame()
    SE.to_csv(odir / "sensitivity.csv", index=False)
    # exploratory, after the primary analysis: 1p/19q within IDH-mutant ALPTDG development patients
    CE = CP = pd.DataFrame()
    Dc, yc, provc = codel_population(mode, DA, seed=None if seed_perm is None else seed_perm * 100 + 7)
    mc = {k: mA[k] for k in G["exploratory_codel"]["models"]}
    if len(Dc) >= 20 and len(set(yc)) == 2:
        ic = DA.reset_index().set_index("patient_id").loc[Dc.patient_id, "index"].to_numpy()
        Xc = tuple(x[ic] for x in XA)
        oc, _, _, rt, info, au = run_models(Dc, Xc, yc, stable, mc, jobs, seed)
        audits.append(au.assign(cohort=ALP, analysis="exploratory 1p/19q"))
        oc["y_used"], oc["codel_provenance"] = yc, provc
        oc.to_parquet(odir / "oof_codel_exploratory.parquet", index=False)
        CE = evaluate(Dc, yc, oc, mc, S.boot_idx(len(yc), B, seed, yc), ALP).assign(analysis="all labels")
        meas = provc == "measured"
        if meas.sum() < len(yc) and len(set(yc[meas])) == 2:
            Dcm = Dc[meas].reset_index(drop=True)
            ocm, _, _, rt, info, au = run_models(Dcm, tuple(x[meas] for x in Xc), yc[meas], stable, mc, jobs, seed)
            audits.append(au.assign(cohort=ALP, analysis="exploratory 1p/19q, measured only"))
            CE = pd.concat([CE, evaluate(Dcm, yc[meas], ocm, mc, S.boot_idx(int(meas.sum()), B, seed, yc[meas]), ALP)
                            .assign(analysis=f"measured labels only (n={meas.sum()})")])
        grp = np.where(yc == 1, "codeleted", "intact")
        CP = pd.DataFrame({"label": grp, "provenance": provc, "p": oc[PM].to_numpy()}).groupby(
            ["label", "provenance"]).p.agg(n="size", mean_predicted_probability="mean").reset_index()
    CE.to_csv(odir / "codel_exploratory.csv", index=False)
    stab = pd.DataFrame([dict(fold=k, training_patients=v["n_patients"], stable_features=len(v["cols"]),
                              of=len(radcols)) for k, v in stable.items()])
    stab.to_csv(odir / "stable_features_per_fold.csv", index=False)
    AU = pd.concat(audits)
    AU.to_csv(odir / "separation_audit.csv", index=False)
    pd.DataFrame(runtime).to_csv(odir / "runtime.csv", index=False)
    # criterion
    prim = M[(M.cohort == ALP) & (M.model == PM)].iloc[0]
    met = bool(prim.diff_ci_low > 0)
    nm = G["primary"]["if_not_met"]
    sentence = (f"Criterion met: the AUROC difference (radiomics plus age minus age only) is {prim.diff_vs_age:+.3f} "
                f"(95% CI {prim.diff_ci_low:+.3f} to {prim.diff_ci_high:+.3f}), above 0." if met else
                f"{nm[0].upper() + nm[1:]}: the AUROC difference (radiomics plus age minus age only) is "
                f"{prim.diff_vs_age:+.3f} (95% CI {prim.diff_ci_low:+.3f} to {prim.diff_ci_high:+.3f}).")
    verdict = "MET" if met else "NOT MET"
    hashes = dict(split_sha256=split_sha, code_sha256=code_sha256(),
                  tables={f: sha256(out("tables") / f"{f}.parquet") if (out("tables") / f"{f}.parquet").exists() else None
                          for f in TABLES.values()})
    if lock:
        hashes.update(prereg_sha256=lock["prereg_sha256"], prereg_frozen_copy=lock["frozen_copy"],
                      prereg_frozen_at=lock["frozen_at"], code_snapshot_sha256=lock.get("code_snapshot_sha256"),
                      lock_written=lock.get("written"))
    (odir / "result.json").write_text(json.dumps(dict(mode=mode, permutation=seed_perm, started=t_start,
                                                      finished=now(), verdict=verdict, sentence=sentence,
                                                      separation_audit=dict(fits=len(AU), violations=0),
                                                      hashes=hashes), indent=1, default=str))
    title = "TRUE LABELS (REPORT 2)" if mode == "true" else f"SHUFFLED LABELS (permutation seed {seed_perm}; a check of the code)"
    cols = ["cohort", "model", "role", "n", "n_positive", "auc", "ci_low", "ci_high", "diff_vs_age", "diff_ci_low",
            "diff_ci_high", "delong_p", "per_fold_mean"]
    write_md(odir / "report.md", [
        f"# Gate 0 (protocol v6): {title}", "", f"run started {t_start}, finished {now()}", "",
        (f"**{sentence}**" if mode == "true" else f"Primary rule on shuffled labels: {verdict} (expected NOT MET). "
         f"[{sentence}]"), "",
        f"Separation rule: {len(AU)} fits audited; none was given a patient of its outer fold.", "",
        "## All AUROCs and differences with age only (pooled out-of-fold, patient-level bootstrap 95% CI, "
        f"{B} resamples); n_positive = IDH-mutant", ""] + md_table(M[[c for c in cols if c in M]]) +
        ["", "Classifier chosen by the nested pipeline in each outer fold:", ""] + md_table(chosen) +
        ["", "## Thresholds (outer fold k: Youden on an inner cross-validation within the other four folds)", ""] +
        md_table(TH[[c for c in ["cohort", "model", "sensitivity", "sens_ci_low", "sens_ci_high", "specificity",
                                 "spec_ci_low", "spec_ci_high", "final_test_threshold_youden_pooled_oof"] if c in TH]]) +
        ["", "## RQ1: PDGM development folds vs ALPTDG (descriptive difference)", "",
         "The cross-cohort comparison involves different patients, IDH proportions and selection: it cannot isolate "
         "the effect of treatment.", ""] + md_table(R1) +
        ["", f"## RQ1: development pre/post pairs ({len(pair_ids)} patients; held-out pairs never used; descriptive)",
         ""] + md_table(PS) +
        ["", f"## Encoder-eligible development patients: {len(E)} (out-of-fold; descriptive; source {esrc})", ""] +
        md_table(ER) + ["", "## Sensitivity", ""] + md_table(SE) +
        ["", "## Exploratory (after the primary analysis): 1p/19q codeletion within IDH-mutant ALPTDG development "
         "patients (n_positive = codeleted)" + ("" if mode == "true" else "; shuffled run: random patients and "
                                                  "pseudo-labels"), ""] + md_table(CE) +
        ["", "Mean predicted probability of codeletion (nested radiomics plus age) by label and provenance:", ""] +
        md_table(CP) +
        ["", "## Stable features per outer fold (ICC(2,1) > 0.5, training-fold ALPTDG patients)", ""] + md_table(stab) +
        ["", "## Hashes", "", f"```\n{json.dumps(hashes, indent=1, default=str)}\n```", "",
         "## Runtime per model (s, sum over folds incl. inner threshold fits)", ""] + md_table(pd.DataFrame(runtime)))
    return M, verdict, pd.DataFrame(runtime), SE


# ------------------------------------------------------------------------------------------------ self-test
def selftest(T, fold_of, man, checks, jobs, odir):
    """automatic checks with permuted labels (seed 999): input checks (load), stable features from the training folds
    only, the fingerprint of every fitted object of an outer fold (outer fit and inner threshold fits) unchanged when
    that fold's features and labels are replaced, fold predictions unchanged when only its labels are flipped, planted
    leak not learned, positive control learned"""
    odir.mkdir(parents=True, exist_ok=True)
    radcols = [c for c in T["rad"].columns if "__" in c]
    volcols = [c for c in T["vol"].columns if c not in META]
    D = cohort_data(ALP, T, fold_of)
    Xr, Xv, age = features(D.scan_id, T, radcols, volcols)
    y = labels("shuffled", D, seed=999)
    folds = D.fold.to_numpy()
    rng = np.random.default_rng(7)
    res = {f"input check: {k}": v for k, v in checks.items()}
    # 1. stable features (ICC) do not depend on the outer-fold patients
    st0 = icc_sets(T, fold_of, radcols, G["icc_threshold"])
    T2 = dict(T)
    ok_icc = True
    for k in range(5):
        test_p = set(D.patient_id[folds == k])
        r = T["rad"].copy()
        m = r.patient_id.isin(test_p).to_numpy()
        r.loc[m, radcols] = rng.normal(size=(m.sum(), len(radcols)))
        T2["rad"] = r
        st1 = icc_sets(T2, fold_of, radcols, G["icc_threshold"])
        ok_icc &= np.array_equal(st0[k]["cols"], st1[k]["cols"]) and not (st0[k]["patients"] & test_p)
    res["stable feature set (ICC) fitted on the other four folds only"] = bool(ok_icc)
    # 2. fitted objects of outer fold k (outer model + inner threshold models) never saw fold k
    mods = {m: G["models_alptdg"][m] for m in (REF, "radiomics+age__l1_logreg", "stable_radiomics+age__nested", PM)}
    k = 2
    o1, _, inn1, _, _, A1 = run_models(D, (Xr, Xv, age), y, st0, mods, jobs, 0, thr_models=THR_MODELS, only_folds=[k])
    te = folds == k
    Xr2, Xv2, age2, y2 = Xr.copy(), Xv.copy(), age.copy(), y.copy()
    Xr2[te] = rng.normal(size=(te.sum(), Xr.shape[1]))
    Xv2[te] = rng.normal(size=(te.sum(), Xv.shape[1]))
    age2[te] = rng.uniform(20, 80, te.sum())
    y2[te] = 1 - y2[te]
    o2, _, inn2, _, _, A2 = run_models(D, (Xr2, Xv2, age2), y2, st0, mods, jobs, 0, thr_models=THR_MODELS, only_folds=[k])
    f1 = A1.set_index(["kind", "model", "inner_fold"]).fingerprint
    f2 = A2.set_index(["kind", "model", "inner_fold"]).fingerprint
    same = (f1.sort_index() == f2.sort_index())
    res[f"fingerprints of all {len(same)} fitted objects of outer fold {k} unchanged when fold {k} features and labels "
        "are replaced (outer fits, inner threshold fits, nested selection)"] = bool(same.all())
    res[f"inner threshold predictions of outer fold {k} unchanged"] = all(
        np.allclose(inn1[(m, k)], inn2[(m, k)], equal_nan=True) for m in THR_MODELS if (m, k) in inn1)
    res["separation audit: no fit was given a patient of its outer fold"] = bool(
        (A1.fit_patients_in_outer_fold == 0).all() and (A2.fit_patients_in_outer_fold == 0).all())
    # 3. labels of fold k do not change fold k's predictions (labels only)
    y3 = y.copy()
    y3[te] = 1 - y3[te]
    o3, _, _, _, _, _ = run_models(D, (Xr, Xv, age), y3, st0, {REF: mods[REF], PM: mods[PM]}, jobs, 0, only_folds=[k])
    res[f"fold {k} predictions unchanged when only fold {k} labels are flipped"] = all(
        np.allclose(o1.loc[te, m], o3.loc[te, m]) for m in (REF, PM))
    # 4. planted leak: a column equal to the label in the outer-fold rows only must not be learnable
    leak_oof = np.zeros(len(y))
    for kk in range(5):
        tr, tt = np.where(folds != kk)[0], np.where(folds == kk)[0]
        col = np.where(folds == kk, y, 0.0)
        Xk = np.hstack([Xv, col[:, None]])
        leak_oof[tt], _ = fit_predict("logreg", Xk[tr], y[tr], Xk[tt], 0)
    res["planted_test_only_leak_auc"] = round(float(S.auc(y, leak_oof)), 3)
    res["planted test-only leak not learned (AUROC < 0.75)"] = res["planted_test_only_leak_auc"] < 0.75
    # 5. positive control: a column = label + noise in ALL rows must be learned (labels and predictions aligned)
    sig = y + rng.normal(0, 0.3, len(y))          # expected AUROC about 0.99
    pos = np.zeros(len(y))
    for kk in range(5):
        tr, tt = np.where(folds != kk)[0], np.where(folds == kk)[0]
        Xk = np.hstack([Xv, sig[:, None]])
        pos[tt], _ = fit_predict("logreg", Xk[tr], y[tr], Xk[tt], 0)
    res["positive_control_auc"] = round(float(S.auc(y, pos)), 3)
    res["positive control learned (AUROC > 0.85)"] = res["positive_control_auc"] > 0.85
    res = {kk: (bool(v) if isinstance(v, (bool, np.bool_)) else v) for kk, v in res.items()}
    (odir / "checks.json").write_text(json.dumps(res, indent=1))
    pd.concat([A1.assign(run="original"), A2.assign(run=f"fold {k} replaced")]).to_csv(odir / "fingerprints.csv",
                                                                                         index=False)
    failed = [kk for kk, v in res.items() if v is False]
    write_md(odir / "report.md", ["# Gate 0 self-test (permuted labels only)", "", now(), ""] +
             [f"- {kk}: **{v}**" for kk, v in res.items()] +
             ["", f"**{'ALL CHECKS PASSED' if not failed else 'FAILED: ' + str(failed)}**"])
    return not failed


# ------------------------------------------------------------------------------------------------ shuffled summary
def shuffled(T, fold_of, man, checks, split_sha, jobs, od, eligibility):
    allm, allrt = [], []
    for s in G["shuffled_test"]["permutation_seeds"]:
        print(f"== permutation {s}", flush=True)
        M, verdict, rt, SE = gate0_run("shuffled", s, T, fold_of, man, split_sha, jobs, od / f"perm_{s}", eligibility)
        allm.append(M.assign(permutation=s, verdict=verdict, analysis="main"))
        if len(SE) and "ci_low" in SE:
            allm.append(SE[SE.analysis.str.startswith("measured")].assign(permutation=s, verdict="", analysis="measured only"))
        allrt.append(rt.assign(permutation=s))
    M = pd.concat(allm, ignore_index=True)
    M["ci_excludes_half"] = (M.ci_low > 0.5) | (M.ci_high < 0.5)
    M["ci_above_half"] = M.ci_low > 0.5
    M["ci_below_half"] = M.ci_high < 0.5
    M.to_csv(od / "all_metrics.csv", index=False)
    audit_ok = all((od / f"perm_{s}/separation_audit.csv").exists() for s in G["shuffled_test"]["permutation_seeds"])
    C, ok, summ = shuffled_checks(M, checks, audit_ok)
    RT = pd.concat(allrt).groupby(["cohort", "model"]).seconds.mean().round(1).reset_index().rename(
        columns={"seconds": "mean_seconds_per_run"})
    (od / "checks.json").write_text(json.dumps(dict(checks=C, passed=ok), indent=1))
    write_md(od / "report.md", [
        "# Gate 0 code on shuffled labels (protocol v6; Part A step 7)", "", now(), ""] +
        [f"- {k}: **{v}**" for k, v in C.items()] +
        ["", f"**{'OK: no shuffled AUROC above chance level, no sign of leakage' if ok else 'FAILED: see the checks above'}**",
         ""] + md_table(summ) + ["", "## Mean runtime per model and run (s)", ""] + md_table(RT))
    return ok


def shuffled_checks(M, checks, audit_ok, extra_aucs=None):
    """one-sided rule (leak direction; amendment of 2026-11-29): FAIL only if any shuffled AUROC > max_auc or the mean
    shuffled AUROC across models and permutations > max_mean_auc. M = pooled metrics of the permutation runs (columns
    cohort, model, analysis, permutation, auc, ci_low, ci_high, verdict); extra_aucs = AUROCs of extra permutations
    (one model), included in the maximum only. Returns (checks, passed, summary table)."""
    st = G["shuffled_test"]
    hi, mhi = st["max_auc"], st["max_mean_auc"]
    ci_above, ci_below = int((M.ci_low > 0.5).sum()), int((M.ci_high < 0.5).sum())
    allv = np.concatenate([M.auc.to_numpy(float), np.asarray(extra_aucs if extra_aucs is not None else [], float)])
    prim = M[(M.model == PM) & (M.cohort == ALP) & (M.analysis == "main")]
    C = {f"input check: {k}": bool(v) for k, v in checks.items()}
    C[f"no shuffled AUROC above {hi} ({len(allv)} AUROCs: all models, both cohorts, measured-only refits"
      + (f", {len(extra_aucs)} extra permutations" if extra_aucs is not None else "") + f"; maximum {allv.max():.3f}, "
      f"minimum {allv.min():.3f}, reported)"] = bool((allv <= hi).all())
    C[f"mean shuffled AUROC across models and permutations {M.auc.mean():.3f} <= {mhi} ({len(M)} AUROCs)"] = \
        bool(M.auc.mean() <= mhi)
    C["primary criterion NOT met on every permutation (expected under permuted labels)"] = \
        bool((prim.verdict == "NOT MET").all())
    C["separation audit passed in every run (a violation stops the run)"] = bool(audit_ok)
    ok = all(C.values())
    C[f"(reported, not a criterion) 95% CIs entirely above 0.5: {ci_above} of {len(M)}; entirely below 0.5: {ci_below}"] = True
    summ = M.assign(ci_above_half=M.ci_low > 0.5, ci_below_half=M.ci_high < 0.5).groupby(
        ["cohort", "model", "analysis"]).agg(auc_mean=("auc", "mean"), auc_min=("auc", "min"), auc_max=("auc", "max"),
                                             ci_above_half=("ci_above_half", "sum"),
                                             ci_below_half=("ci_below_half", "sum")).reset_index()
    return C, ok, summ


# ------------------------------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["shuffled", "true"], default="shuffled")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--tables", default=None)
    ap.add_argument("--split", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--jobs", type=int, default=JOBS)
    ap.add_argument("--eligibility", default=None)
    ap.add_argument("--verify-lock", action="store_true")
    a = ap.parse_args()
    if a.mode == "true" and os.environ.get("G0_QUICK") == "1":
        raise SystemExit("--mode true refused with G0_QUICK=1")
    tables = Path(a.tables) if a.tables else out("tables")
    sdir = Path(a.split) if a.split else split_dir()
    T, fold_of, checks, split_sha, man = load(tables, sdir)
    lock = None
    if a.verify_lock:
        L, got = verify_lock(split_sha, tables)
        print(f"lock OK: frozen {L['frozen_at']}, PREREGISTRATION.md {got['prereg_sha256'][:16]}..., code "
              f"{got['code_sha256'][:16]}..., split {split_sha[:16]}..., {len(got['tables'])} tables")
        return
    if a.mode == "true" and not a.selftest:
        lock, _ = verify_lock(split_sha, tables)          # before anything else
    ok, why = tabpfn_ok()
    if not ok:
        if a.mode == "true" or os.environ.get("G0_REQUIRE_TABPFN") == "1":
            raise SystemExit(f"TabPFN unavailable ({why}): the nested pipeline would differ from the shuffled run")
        print("TabPFN unavailable, left out of the nested pipeline and its own model:", why)
        os.environ["G0_NO_TABPFN"] = "1"
        G["models_alptdg"].pop("radiomics+age__tabpfn", None)
    if a.selftest:
        od = Path(a.out) if a.out else out("gate0_selftest")
        raise SystemExit(0 if selftest(T, fold_of, man, checks, a.jobs, od) else 1)
    if a.mode == "true":
        od = Path(a.out) if a.out else out("gate0_TRUE")
        if (od / "report.md").exists():
            raise SystemExit(f"--mode true refused: {od} already holds a true-label run (Gate 0 runs once)")
        gate0_run("true", None, T, fold_of, man, split_sha, a.jobs, od, a.eligibility, lock)
        return
    od = Path(a.out) if a.out else out("gate0_shuffled")
    raise SystemExit(0 if shuffled(T, fold_of, man, checks, split_sha, a.jobs, od, a.eligibility) else 1)


if __name__ == "__main__":
    main()
