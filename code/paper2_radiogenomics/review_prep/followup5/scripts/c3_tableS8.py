"""POST HOC, read-only (follow-up 5, 30 Dec 2026). C3: what the last column of Table S8 ("Mean over seeds") is.
Saved out-of-fold predictions only (the frozen analyse_ablation.py functions, imported unchanged); no model, no
fitting, no inference. Development patients (189). No identifier is written.

Reproduction first (stops on any difference):
  R0 SHA-256 of analyse_ablation.py and of the ablation analysis outputs (ANALYSIS/SHA256SUMS);
  R1 with analyse_ablation.oof_wide (frozen), the AUROC of the per-patient MEAN PROBABILITY over the three seeds equals
     auroc_seed_mean.csv (auroc_est, full precision) for the 5 deep models, and each seed's AUROC equals
     auroc_per_seed.csv (auroc_est);
  R2 the 3-decimal values equal Table S8 (seeds 0-2 and "Mean over seeds").
Then, for information: the mean of the three per-seed AUROCs (what the column is NOT).
  ~/venvs/gate0/bin/python -I -B c3_tableS8.py <out_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common5 as C  # noqa: E402

KIT = C.R / "lambda_ablation_20261228/kit/mac"
sys.path.insert(0, str(KIT))
import analyse_ablation as AB  # noqa: E402  (frozen ablation analysis, unchanged; nothing is written by importing it)

ANA = C.H / "paper2_ablation_results/ANALYSIS"
TABLE_S8 = {"armA": (0.887, 0.890, 0.874, 0.895), "abl1_no_region_tokens": (0.848, 0.823, 0.798, 0.849),
            "abl2_no_absent_token": (0.873, 0.903, 0.881, 0.903), "abl3_tokens_no_transformer": (0.871, 0.875, 0.852, 0.875),
            "imaging_only": (0.847, 0.870, 0.834, 0.871)}


def main(out):
    out = Path(out)
    checks = {}
    C.src(KIT / "analyse_ablation.py", "dcb9d038a5dfc64883d90ffcb447fb3d6a3011de1de6dbf89eb13af805b432dc")
    sums = {ln.split()[1]: ln.split()[0] for ln in (ANA / "SHA256SUMS").read_text().splitlines() if ln.strip()}
    for f in ("auroc_seed_mean.csv", "auroc_per_seed.csv", "ABLATION_ANALYSIS.md"):
        C.src(ANA / f, sums[f])
    checks["R0_inputs_sha256"] = "all match"
    sm = pd.read_csv(ANA / "auroc_seed_mean.csv", float_precision="round_trip").set_index("model")
    ps = pd.read_csv(ANA / "auroc_per_seed.csv", float_precision="round_trip").set_index(["model", "seed"])
    L = pd.read_csv(AB.BUNDLE / "labels_dev.csv", usecols=["patient_id", "idh_binary"])
    yb = dict(zip(L.patient_id, L.idh_binary))
    fits = AB.ablation_fits(Path(C.H / "paper2_ablation_results/abl_20261228"), False)
    W = {"armA": AB.oof_wide(AB.merged_fits("armA")), "imaging_only": AB.oof_wide(AB.merged_fits("imaging_only"))}
    W.update({v: AB.oof_wide(f) for v, f in fits.items()})
    pids = W["armA"].patient_id.tolist()
    y = np.array([yb[p] for p in pids])
    rows, maxd = [], 0.0
    for m in TABLE_S8:
        Wm = W[m].set_index("patient_id").loc[pids]
        if Wm[["p_s0", "p_s1", "p_s2"]].isna().any().any():
            C.stop(f"{m}: missing seed prediction")
        a_mean_prob = C.S.auc(y, Wm["p"].to_numpy())
        a_seed = [C.S.auc(y, Wm[f"p_s{s}"].to_numpy()) for s in range(3)]
        d = [abs(a_mean_prob - sm.loc[m, "auroc_est"])] + [abs(a_seed[s] - ps.loc[(m, s), "auroc_est"]) for s in range(3)]
        maxd = max(maxd, *d)
        if max(d) > 1e-12:
            C.stop(f"R1 {m}: {d}")
        got = tuple(round(v + 1e-12, 3) for v in a_seed + [a_mean_prob])
        if got != TABLE_S8[m]:
            C.stop(f"R2 {m}: {got} vs Table S8 {TABLE_S8[m]}")
        rows.append(dict(model=m, n=len(pids), n_mut=int(y.sum()), auroc_seed0=a_seed[0], auroc_seed1=a_seed[1],
                         auroc_seed2=a_seed[2], auroc_of_mean_probability=a_mean_prob,
                         mean_of_three_seed_aurocs=float(np.mean(a_seed))))
    checks["R1_auroc_files_reproduced"] = f"5 models x (seed mean + 3 seeds), max abs difference {maxd:.1e}"
    checks["R2_table_S8_values_reproduced"] = "5 of 5 rows, 4 columns"
    T = pd.DataFrame(rows)
    T.to_csv(out / "c3_tableS8.csv", index=False, float_format="%.6f")
    lines = (KIT / "analyse_ablation.py").read_text().splitlines()
    (out / "c3_code_lines.txt").write_text("".join(f"{i:4d}  {lines[i - 1]}\n" for i in
                                                   list(range(135, 148)) + list(range(186, 191)) + list(range(201, 208))))
    (out / "c3_checks.json").write_text(json.dumps(dict(checks=checks, sources=C.SOURCES), indent=1))
    print(json.dumps(checks, indent=1))
    print(T.to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
