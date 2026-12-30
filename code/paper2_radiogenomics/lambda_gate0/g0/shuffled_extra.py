"""Part A, extra check (instruction of 2026-11-29, step 2): more shuffled-label permutations for ONE model (default the
random forest), ALPTDG development folds of the final split, same patient-level folds and the same pipeline as the
Gate 0 run. Labels are permuted exactly as in g0/gate0.py (permutation seed s -> generator seed 100 * s); the true
label order is never used. Seeds 1-3 reproduce the Lambda permutations (reproducibility check), the others are new.

  python -m g0.shuffled_extra --split <final split folder> --out <folder> [--seeds 1-23] [--model ...] [--jobs 8]
Writes aucs.csv, summary.json, report.md. Separation audit: every fit's training patients are checked against its
outer fold (the run stops on an overlap)."""
import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .common import ALP, md_table, now, out, write_md
from . import stats as S
from .gate0 import G, META, _init, _task, cohort_data, features, labels, load, matrix


def seeds_arg(s):
    a, b = s.split("-") if "-" in s else (s, s)
    return list(range(int(a), int(b) + 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--tables", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", default="1-23")
    ap.add_argument("--model", default="radiomics+age__random_forest")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--lambda-shuffled", default=None, help="gate0_shuffled/all_metrics.csv of the Lambda run")
    a = ap.parse_args()
    od = Path(a.out)
    od.mkdir(parents=True, exist_ok=True)
    T, fold_of, checks, split_sha, _ = load(Path(a.tables) if a.tables else out("tables"), Path(a.split))
    radcols = [c for c in T["rad"].columns if "__" in c]
    volcols = [c for c in T["vol"].columns if c not in META]
    D = cohort_data(ALP, T, fold_of)
    Xr, Xv, age = features(D.scan_id, T, radcols, volcols)
    sp = G["models_alptdg"][a.model]
    folds, ids = D.fold.to_numpy(), D.patient_id.to_numpy()
    seeds = seeds_arg(a.seeds)
    Y = {s: labels("shuffled", D, seed=s * 100) for s in seeds}       # as gate0_run (ALPTDG: seed_perm * 100)
    tasks = []
    for s in seeds:
        for k in sorted(set(folds)):
            M = matrix(sp, Xr, Xv, age, None, k)
            tr, te = np.where(folds != k)[0], np.where(folds == k)[0]
            tasks.append(((s, k), sp["learner"], M[tr], Y[s][tr], ids[tr], M[te], G["seed"]))
    t0 = time.time()
    print(f"{now()} {len(tasks)} fits ({len(seeds)} permutations x 5 folds), {a.jobs} workers", flush=True)
    with ProcessPoolExecutor(a.jobs, initializer=_init) as ex:
        res = list(ex.map(_task, tasks, chunksize=1))
    wall = time.time() - t0
    oof = {s: np.full(len(ids), np.nan) for s in seeds}
    audit, secs = [], []
    for (s, k), p, info, sec, seen, _ in res:
        te = folds == k
        oof[s][te] = p
        audit.append(len(set(seen) & set(ids[te])))
        secs.append(sec)
    if any(audit):
        raise SystemExit("SEPARATION CHECK FAILED: a fit saw its outer fold")
    R = pd.DataFrame([dict(permutation=s, auc=S.auc(Y[s], oof[s]), new=s > 3) for s in seeds])
    if a.lambda_shuffled and Path(a.lambda_shuffled).exists():
        L = pd.read_csv(a.lambda_shuffled)
        L = L[(L.cohort == ALP) & (L.model == a.model) & (L.analysis == "main")].set_index("permutation").auc
        R["lambda_auc"] = R.permutation.map(L)
    R.to_csv(od / "aucs.csv", index=False)
    new = R[R.new].auc.to_numpy()
    allv = R.auc.to_numpy()
    q = lambda v: dict(n=int(len(v)), min=float(v.min()), p5=float(np.percentile(v, 5)), mean=float(v.mean()),  # noqa: E731
                       median=float(np.median(v)), max=float(v.max()), sd=float(v.std(ddof=1))) if len(v) > 1 else {}
    ref = 0.329
    summ = dict(written=now(), model=a.model, split_sha256=split_sha, seeds=seeds, fits=len(tasks),
                fit_seconds_sum=round(float(sum(secs)), 1), wall_seconds=round(wall, 1), jobs=a.jobs,
                separation_audit=dict(fits=len(audit), violations=0), new_permutations=q(new), all_permutations=q(allv),
                rank_of_0329_among_new=f"{int((new <= ref).sum())} of {len(new)} new permutations have AUROC <= {ref}",
                percentile_of_0329_among_all=float((allv <= ref + 1e-9).mean() * 100))
    if "lambda_auc" in R:
        rep = R.dropna(subset=["lambda_auc"])
        summ["reproduces_lambda"] = dict(permutations=rep.permutation.tolist(),
                                         max_abs_difference=float((rep.auc - rep.lambda_auc).abs().max()) if len(rep) else None)
    (od / "summary.json").write_text(json.dumps(summ, indent=1))
    write_md(od / "report.md", [
        f"# Extra shuffled-label permutations: {a.model} (ALPTDG development folds)", "", now(), "",
        f"{len(seeds)} permutations ({len(new)} new, seeds 4+; seeds 1-3 repeat the Lambda run), same patient-level "
        f"folds (split SHA-256 {split_sha[:16]}...), same pipeline; labels permuted (true order never used).",
        f"Separation audit: {len(audit)} fits, none was given a patient of its outer fold.", "",
        f"New permutations: {json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in q(new).items()})}",
        f"All permutations: {json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in q(allv).items()})}",
        f"0.329 (Lambda, permutation 3): {summ['rank_of_0329_among_new']}; percentile among all "
        f"{summ['percentile_of_0329_among_all']:.0f}", "", f"Run time {wall / 60:.1f} min ({a.jobs} workers)", ""] +
        md_table(R))


if __name__ == "__main__":
    main()
