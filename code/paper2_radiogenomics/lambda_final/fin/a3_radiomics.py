"""A3: Gate 0 volumetric and PyRadiomics features of the mask conditions (Gate 0 environment and code, unchanged:
g0.extract.one with the Gate 0 parameter file; the same call as stage 6 rq3rad / amendment A on the Mac). Runs with the
Gate 0 Python (PyRadiomics 3.1.0). Condition masks are in unified labels, so every row uses the UCSF-ALPTDG settings
(identity label map; brain mask = non-zero voxels of the four sequences, holes filled).
Not extracted here: the expert condition of the held-out UCSF-ALPTDG examinations and the PDGM examinations (their
Gate 0 features are in the LOCKED tables, read in Phase B only).
  python -m fin.a3_radiomics <job id> <job folder>   -> rad_<job>.csv, vol_<job>.csv, notes_<job>.csv"""
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from .common import FatalError, beat, cfg, inputs, log, procs, shared
from .jobs import rad_plan
from .scans import abs_row, final_scans


def _one(row, params):
    from g0.extract import one
    return one(row, params)


def wanted(C, ids):
    C = C[C.base_scan.isin(ids)]
    return C[~((C.set == "alptdg_heldout") & (C.condition == "expert"))].reset_index(drop=True)


def extract(rows, params, jobs=None):
    """rows: dicts with scan_id (condition id), t1n..t2f, expert_mask (condition file), cohort. -> (F, V, notes)"""
    feats = []
    n = procs(jobs or max(2, (os.cpu_count() or 4) - 6))
    with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn")) as ex:
        futs = {ex.submit(_one, r, params): r["scan_id"] for r in rows}
        for i, f in enumerate(as_completed(futs), 1):
            feats.append(f.result())
            beat(f"radiomics {i}/{len(rows)}")
    F = pd.DataFrame([dict(scan_id=x["scan_id"], **x["pyradiomics"]) for x in feats])
    V = pd.DataFrame([dict(scan_id=x["scan_id"], **x["volumetric"]) for x in feats])
    N = pd.DataFrame([dict(scan_id=x["scan_id"], notes="; ".join(x["notes"]), seconds=x["seconds"]) for x in feats])
    return F, V, N


def run(jid, out):
    from .conds import all_conditions
    st, ids = rad_plan()[jid]
    S = final_scans().set_index("scan_id")
    C = wanted(all_conditions(shared() / "jobs"), ids)
    coh = cfg()["radiomics"]["cohort_settings"]
    rows = []
    for r in C.itertuples():
        b = abs_row(S.loc[r.base_scan].to_dict() | {"scan_id": r.base_scan})
        f = shared() / "conds" / r.base_scan / f"{r.condition}.nii.gz"
        if not f.exists():
            raise FatalError(f"condition mask missing: {f}")
        rows.append(dict(scan_id=r.scan_id, t1n=b["t1n"], t1c=b["t1c"], t2w=b["t2w"], t2f=b["t2f"],
                         expert_mask=str(f), cohort=coh, brain_mask=None))
    params = str(inputs() / "pyradiomics_params.yaml")
    F, V, N = extract(rows, params) if rows else (pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    F.to_csv(out / f"rad_{jid}.csv", index=False)
    V.to_csv(out / f"vol_{jid}.csv", index=False)
    N.to_csv(out / f"notes_{jid}.csv", index=False)
    log(f"{jid}: {len(ids)} examinations, {len(rows)} conditions extracted")


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
