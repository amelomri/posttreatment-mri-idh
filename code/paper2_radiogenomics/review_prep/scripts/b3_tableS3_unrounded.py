"""POST HOC check (review preparation, 28 Dec 2026). Table S3 of the supplement (development out-of-fold AUROCs and
differences from RT-Transformer + age) recomputed from the UNROUNDED AUROCs.

Reads saved out-of-fold predictions only (no model, no inference, no fitting). Aggregation exactly as the frozen
development code: deep models = mean over the 3 seeds of P(IDH-mutant) = p1 + p2, first post-treatment examination
(visit 1), pooled over the 5 outer folds (g12/evaluate.py variant_preds + first_last); radiomics, volumes and age =
the Gate 0 out-of-fold predictions reused by Gate 1 (gate0_oof_alptdg.csv); labels = labels_dev.csv (development
only). AUROC = sklearn roc_auc_score (g12/stats.py auc). The script stops unless every recomputed AUROC and every
recomputed difference rounds to the value printed in the development report it came from.
Run: ~/venvs/gate0/bin/python -I -B b3_tableS3_unrounded.py <out_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

H = Path.home()
MERGED = H / "paper2_gate12_results/MERGED/jobs"
S6 = [H / "paper2_stage6_results/stage6_20261202_2025/run/jobs",
      H / "paper2_stage6_results/helpers/runs/stage6_20261202_2025_w1/jobs",
      H / "paper2_stage6_results/helpers/runs/stage6_20261202_2025_w2/jobs"]
G0 = H / "paper2_gate12_bundle/inputs/gate0_oof_alptdg.csv"
LAB = H / "paper2_gate12_bundle/inputs/labels_dev.csv"
R1 = H / "paper2_gate12_results/MERGED/REPORT_GATE1.md"
R2 = H / "paper2_gate12_results/MERGED/REPORT_GATE2.md"
R6 = H / "paper2_stage6_results/FINAL/REPORT_STAGE6_DEV.md"
# Table S3 (supplementary.tex, tab:dev): row label, source key, printed AUROC, printed difference (model minus arm A)
ROWS = [("Volumes + age", "volumetric+age__logreg", 0.914, +0.019, R1, 17),
        ("RT-Transformer + SupCon", "armC", 0.914, +0.019, R2, 17),
        ("Temporally stable radiomics + age", "stable_radiomics+age__nested", 0.901, +0.007, R1, 18),
        ("RT-Transformer + age (proposed)", "armA", 0.895, None, R1, 15),
        ("3D ResNet-18", "resnet18", 0.892, -0.003, R1, 20),
        ("Segmentation-robust", "robust", 0.882, -0.013, R6, 10),
        ("Radiomics + age (nested)", "radiomics+age__nested", 0.876, -0.019, R1, 16),
        ("RT-Transformer, imaging only", "imaging_only", 0.871, -0.024, R1, 21),
        ("Multi-task segmentation-genotype", "multitask", 0.866, -0.029, R1, 22),
        ("Age only", "age_only", 0.764, -0.130, R1, 19)]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def deep(variant):
    roots = S6 if variant == "robust" else [MERGED]
    files = sorted(f for r in roots for f in r.glob(f"train__{variant}__true__f*_s*/oof_predictions.csv"))
    if len(files) != 15:
        sys.exit(f"{variant}: {len(files)} out-of-fold files, 15 expected")
    D = pd.concat([pd.read_csv(f).assign(seed=f.parent.name[-1]) for f in files])
    D = D[D.visit == 1].assign(p=lambda d: d.p1 + d.p2)
    W = D.pivot_table(index="patient_id", columns="seed", values="p")
    if W.shape[1] != 3 or W.isna().any().any():
        sys.exit(f"{variant}: not 3 seeds for every patient")
    return W.mean(1), [str(f) for f in files]


def main(out):
    out = Path(out)
    L = pd.read_csv(LAB, usecols=["patient_id", "idh_binary"])
    L = L[L.idh_binary.isin([0, 1])]
    y = dict(zip(L.patient_id, L.idh_binary.astype(int)))
    G = pd.read_csv(G0).set_index("patient_id")
    preds, srcs = {}, {}
    for _, k, *_ in ROWS:
        if k in G.columns:
            preds[k] = G[k]
            srcs[k] = [str(G0)]
        else:
            preds[k], srcs[k] = deep(k)
    pid = sorted(set(y) & set.intersection(*[set(v.index) for v in preds.values()]))
    yy = np.array([y[p] for p in pid])
    if len(pid) != 189 or int(yy.sum()) != 102:
        sys.exit(f"patients {len(pid)} ({int(yy.sum())} IDH-mutant): 189 (102) expected")
    auc = {k: float(roc_auc_score(yy, preds[k].loc[pid].to_numpy())) for _, k, *_ in ROWS}
    rows, bad = [], []
    for label, k, a3, d3, rep, line in ROWS:
        d = auc[k] - auc["armA"] if k != "armA" else None
        ra = round(auc[k], 3)
        diff_rounded_aurocs = None if d is None else round(round(auc[k], 3) - round(auc["armA"], 3), 3)
        rd = None if d is None else round(d, 3)
        if ra != a3 or (d is not None and rd != d3):
            bad.append((label, ra, rd))
        rows.append(dict(row=label, model_key=k, n=len(pid), n_idh_mutant=int(yy.sum()), auroc_unrounded=auc[k],
                         auroc_table=a3, diff_unrounded=d, diff_table=d3,
                         diff_of_rounded_aurocs=diff_rounded_aurocs,
                         mismatch=(d is not None and diff_rounded_aurocs != d3),
                         report_source=f"{rep}:{line}", report_sha256=sha(rep)[:16]))
    if bad:
        sys.exit(f"not reproduced: {bad}")
    T = pd.DataFrame(rows)
    T.to_csv(out / "tableS3_unrounded.csv", index=False, float_format="%.6f")
    src = {"labels": [str(LAB), sha(LAB)], "gate0_oof": [str(G0), sha(G0)],
           "deep_oof_files_sha256": {k: {f: sha(f) for f in v} for k, v in srcs.items() if v != [str(G0)]}}
    (out / "b3_sources.json").write_text(json.dumps(src, indent=1))
    print(T[["row", "auroc_unrounded", "auroc_table", "diff_unrounded", "diff_table", "diff_of_rounded_aurocs",
             "mismatch"]].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
