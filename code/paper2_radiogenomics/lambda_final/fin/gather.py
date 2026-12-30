"""Main instance, last job: merges every job's outputs into <shared>/PHASE_A (label-free), with SHA256SUMS, and writes
REPORT_PHASE_A.md (counts, QC failure list, repeat floor, inference settings of every instance, A0 results).
No label is read: Phase B (Mac) does that, once, after A4 has recorded the hashes in DECISIONS_LOG.md."""
import hashlib
import json
from pathlib import Path

import pandas as pd

from .common import FatalError, cfg, log, now, shared
from .conds import all_conditions
from .jobs import cond_plan, mask_plan, model_jobs, rad_plan


def md_table(df):
    """markdown table without the optional 'tabulate' package (not in the pinned environment)"""
    cols = [str(c) for c in df.columns]
    rows = [" | ".join(str(v) for v in r) for r in df.itertuples(index=False)]
    return "\n".join([f"| {' | '.join(cols)} |", "|" + "---|" * len(cols)] + [f"| {r} |" for r in rows])


def _cat(pattern):
    fs = sorted((shared() / "jobs").glob(pattern))
    return pd.concat([pd.read_csv(f) for f in fs if f.stat().st_size > 1], ignore_index=True) if fs else pd.DataFrame()


def run(out):
    J = shared() / "jobs"
    P = shared() / "PHASE_A"
    P.mkdir(exist_ok=True)
    C = all_conditions(J)
    C.to_csv(P / "conditions.csv", index=False)
    Q = _cat("mask__*/qc_*.csv")
    Q.to_csv(P / "mask_qc.csv", index=False)
    E = _cat("cond__*/errors_*.csv")
    E.to_csv(P / "mask_components.csv", index=False)
    pr = [J / j / f"pred_{j}.csv" for j in model_jobs()]
    miss = [str(f) for f in pr if not f.exists()]
    if miss:
        raise FatalError(f"predictions missing: {miss[:3]}")
    D = pd.concat([pd.read_csv(f) for f in pr], ignore_index=True)
    D.to_csv(P / "deep_predictions.csv", index=False)
    F = pd.concat([pd.read_csv(J / j / f"floor_{j}.csv") for j in model_jobs()], ignore_index=True)
    F.to_csv(P / "deep_floor.csv", index=False)
    S = {j: json.loads((J / j / f"settings_{j}.json").read_text()) for j in model_jobs()}
    pd.DataFrame([dict(job=j, **{k: v for k, v in s.items() if k != "written"}) for j, s in S.items()]).to_csv(
        P / "deep_settings.csv", index=False)
    R = _cat("rad__*/rad_*.csv")
    R.to_csv(P / "radiomics_conditions.csv", index=False)
    V = _cat("rad__*/vol_*.csv")
    V.to_csv(P / "volumetric_conditions.csv", index=False)
    N = _cat("rad__*/notes_*.csv")
    N.to_csv(P / "radiomics_notes.csv", index=False)
    run_id = shared().name[len("shared_"):]                  # FIN_SHARED = .../shared_<run id>
    A0 = sorted((shared().parent / "runs").glob(f"{run_id}_*/A0/a0_result.json"))
    a0 = {f.parent.parent.name: json.loads(f.read_text())["passed"] for f in A0}
    # checks (counts only; every mismatch is reported, never fixed)
    want_models = len(cfg()["variants"]) * 15
    n_mod = D.groupby("scan_id").apply(lambda g: g[g.variant != cfg()["multitask"]["variant"]]
                                       [["variant", "fold", "seed"]].drop_duplicates().shape[0])
    incomplete = int((n_mod != want_models).sum())
    qc_fail = Q[~Q.qc_pass.astype(bool)] if len(Q) else Q
    st = pd.read_csv(P / "deep_settings.csv")
    envs = st[["torch", "cuda", "cudnn", "gpu", "deterministic_algorithms", "cudnn_deterministic", "cudnn_benchmark",
               "tf32_matmul", "tf32_cudnn", "autocast", "dtype", "batch_size"]].drop_duplicates()
    rad_want = C[~((C.set == "alptdg_heldout") & (C.condition == "expert")) & (C.set != "pdgm_pair")]
    rad_missing = sorted(set(rad_want.scan_id) - set(R.scan_id if len(R) else []))
    md = [f"# Phase A report (blind), written {now()}", "",
          "No IDH or molecular label was read. Every number below is a count or a check.", "",
          "## Counts", "",
          f"- examinations: {C.base_scan.nunique()} ({C.groupby('set').base_scan.nunique().to_dict()})",
          f"- conditions: {len(C)} ({C.groupby('set').size().to_dict()})",
          f"- masks: {len(Q)} (jobs {len(mask_plan())}); conditions jobs {len(cond_plan())}; inference jobs "
          f"{len(model_jobs())}; radiomics jobs {len(rad_plan())}",
          f"- deep predictions: {len(D)}; conditions without all {want_models} fold-model predictions of the four "
          f"final models: {incomplete}",
          f"- multi-task predictions: {int((D.variant == cfg()['multitask']['variant']).sum())} "
          "(held-out UCSF-ALPTDG expert condition, visit 1; 15 models)",
          f"- radiomics: {len(R)} conditions extracted; expected but missing: {len(rad_missing)} {rad_missing[:10]}",
          "", "## Repeat floor (12 rows per fold model, reverse order)", "",
          f"- max |difference| {F.abs_diff.max():.3g}; 95th percentile {F.abs_diff.quantile(0.95):.3g}; n {len(F)}",
          "", "## Inference settings (every job)", "", md_table(envs), "",
          "## A0 gate of every instance", "", *(f"- {k}: {'PASSED' if v else 'FAILED'}" for k, v in a0.items()), "",
          f"## Mask QC failures ({len(qc_fail)}; reported, never fatal; the masks are used as predicted)", ""]
    md += [md_table(qc_fail) if len(qc_fail) else "none"]
    (P / "REPORT_PHASE_A.md").write_text("\n".join(md) + "\n")
    sums = "".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(P.glob("*"))
                   if f.is_file() and f.name != "SHA256SUMS")
    (P / "SHA256SUMS").write_text(sums)
    (P / "DONE").write_text(now() + "\n")
    Path(out, "gather.txt").write_text(f"PHASE_A written {now()}\n")
    log(f"PHASE_A written: {len(C)} conditions, {len(D)} deep predictions, {len(R)} radiomics rows")
