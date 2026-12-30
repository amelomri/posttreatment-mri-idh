"""Amendment B (draft): Youden thresholds recomputed from the DETERMINISTIC out-of-fold predictions (Mac, no GPU).

  python thresholds_det.py --pred <detinf_predictions.csv> [--previous <stage-6 FINAL/final_thresholds.json>] --out <dir>
Deep models (arm A, arm C, robust, imaging-only): expert-mask condition, first examination (visit 1) of each of the 189
development patients, P(IDH-mutant) averaged over the 3 seeds of the patient's own outer-fold models (out of fold), pooled
over the 5 folds; threshold = Youden index on the pooled predictions (same rule and code as stage 6). Radiomics, volumetric
and age-only thresholds do not depend on the deep inference: copied unchanged from the stage-6 file.
Writes <out>/final_thresholds_deterministic.json (new thresholds, the stage-6 values for comparison, SHA-256 of the
predictions file) and <out>/oof_deterministic_visit1.csv. Refuses unless every model has 189 patients x 3 seeds.
Also (2026-12-04, for the execution summary): old (mixed-precision, stored) vs new (deterministic) out-of-fold results per
deep model from <pred folder>/detinf_vs_stored.csv: AUROC with 95% CI (patient bootstrap stratified by IDH class, 2,000,
seed 2026, same rows: visit 1, mean over seeds, n=189), Youden threshold, median / maximum |difference| of the
predictions (every expert-mask prediction of the fold models, both visits) -> <out>/deterministic_vs_mixed_precision.csv.
Labels: development labels of the amendment lock (labels_dev.csv); never any held-out or external file."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # kit: g12.stats (same bootstrap as the analyses)
from g12 import stats as S  # noqa: E402

H = Path.home()
INP = H / "paper2_amend_bundle" / "inputs"
DEEP = ["armA", "armC", "robust", "imaging_only"]


def youden(y, p):                                   # identical to mac/amend_mac.py (stage 6)
    from sklearn.metrics import roc_curve
    fpr, tpr, thr = roc_curve(y, p)
    return float(min(thr[int(np.argmax(tpr - fpr))], 1.0))


def compare(f, y, prev, problems):
    """old (mixed precision, stored out-of-fold) vs new (deterministic) per deep model; None if the file is missing"""
    if not Path(f).is_file():
        problems.append(f"{f}: missing (old vs new comparison not written)")
        return None
    C = pd.read_csv(f)
    C = C[C.condition == "expert"]
    out = []
    for v in DEEP:
        V = C[C.variant == v]
        if V.empty:
            continue
        W = V[V.visit == 1].groupby(["patient_id", "fold"])[["p_mut", "p_stored"]].mean().reset_index()
        yy = W.patient_id.map(y).to_numpy()
        idx = S.boot_idx(yy, 2000, 2026)
        an, ao = S.auc_ci(yy, W.p_mut, idx), S.auc_ci(yy, W.p_stored, idx)
        d = (V.p_mut - V.p_stored).abs()
        dp = (W.p_mut - W.p_stored).abs()
        out.append(dict(model=v, n_patients=len(W), auroc_old=ao[0], auroc_old_lo=ao[1], auroc_old_hi=ao[2],
                        auroc_new=an[0], auroc_new_lo=an[1], auroc_new_hi=an[2],
                        youden_old=youden(yy, W.p_stored), youden_new=youden(yy, W.p_mut),
                        youden_stage6_file=prev.get(v, {}).get("threshold"),
                        n_predictions=len(V), diff_median=float(d.median()), diff_max=float(d.max()),
                        diff_patient_median=float(dp.median()), diff_patient_max=float(dp.max())))
    return pd.DataFrame(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True)
    ap.add_argument("--previous", default=str(H / "paper2_stage6_results/FINAL/final_thresholds.json"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--labels", default=str(INP / "labels_dev.csv"))
    ap.add_argument("--shuffled-labels", type=int, default=None, help="code test only")
    a = ap.parse_args()
    P = pd.read_csv(a.pred)
    L = pd.read_csv(a.labels)
    y = dict(zip(L.patient_id, L.idh_binary))
    if a.shuffled_labels is not None:
        ks = sorted(y)
        y = dict(zip(ks, np.random.default_rng(a.shuffled_labels).permutation([y[k] for k in ks])))
    prev = json.loads(Path(a.previous).read_text())["thresholds"] if Path(a.previous).exists() else {}
    X = P[(P.condition == "expert") & (P.visit == 1)]
    out, rows, problems = {}, [], []
    for v in DEEP:
        V = X[X.variant == v]
        if V.empty:
            problems.append(f"{v}: no predictions")
            continue
        n_seed = V.groupby("patient_id").seed.nunique()
        W = V.groupby(["patient_id", "fold"]).p_mut.mean().reset_index()
        if len(W) != 189 or W.patient_id.duplicated().any() or (n_seed != 3).any():
            problems.append(f"{v}: {W.patient_id.nunique()} patients, seeds per patient {sorted(set(n_seed))}")
            continue
        t = youden(W.patient_id.map(y), W.p_mut)
        old = prev.get(v, {}).get("threshold")
        out[v] = dict(threshold=t, n=len(W), n_seeds=3, previous_stage6=old,
                      change=None if old is None else t - old,
                      source="deterministic re-inference (amendment B): pooled out-of-fold, expert masks, visit 1, "
                             "mean over seeds (n=189)")
        rows.append(W.assign(variant=v))
    cmp = compare(Path(a.pred).parent / "detinf_vs_stored.csv", y, prev, problems)
    for m, d in prev.items():                       # radiomics, volumetric, age: unchanged
        if m not in DEEP:
            out[m] = dict(d, note="unchanged (does not depend on the deep inference)")
    sha = hashlib.sha256(Path(a.pred).read_bytes()).hexdigest()
    res = dict(written=time.strftime("%F %T"), predictions=str(a.pred), predictions_sha256=sha,
               shuffled_labels_code_test=a.shuffled_labels, thresholds=out, problems=problems)
    o = Path(a.out)
    o.mkdir(parents=True, exist_ok=True)
    name = "final_thresholds_deterministic" + ("_SHUFFLED_TEST" if a.shuffled_labels is not None else "") + ".json"
    (o / name).write_text(json.dumps(res, indent=1))
    if rows:
        pd.concat(rows).to_csv(o / "oof_deterministic_visit1.csv", index=False)
    if cmp is not None:
        cmp.to_csv(o / ("deterministic_vs_mixed_precision" + ("_SHUFFLED_TEST" if a.shuffled_labels is not None else "")
                        + ".csv"), index=False)
        print(cmp.to_string(index=False))
    print(json.dumps(res, indent=1))
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
