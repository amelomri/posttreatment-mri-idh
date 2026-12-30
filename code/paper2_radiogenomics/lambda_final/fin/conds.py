"""Mask conditions of every Phase A examination (amendment B and section C definitions, frozen code
g12.rq3masks.conditions; same writing as g12.post._cond_one / g12.detinf._indep_one):
  expert                                  the expert mask in unified labels (every examination)
  auto, restoreET_<i>, relabelET_<j>      eligible-fold automatic mask and its single corrections (eligible only)
  indep, indep_restoreET_<i>, indep_relabelET_<j>   independent-model mask and its single corrections
                                          (UCSF-ALPTDG held-out and UCSD-PTGBM)
The PDGM pair examinations (pre-operative) have the expert condition only.
Condition masks: uint8 NIfTI with the expert mask's affine and header, labels 1 NETC, 2 SNFH, 3 ET, 4 RC.
  python -m fin.conds <job id> <job folder>        -> conds/<scan>/<condition>.nii.gz, conditions_<job>.csv,
                                                       errors_<job>.csv (component summary per mask source)
  build_npz(rows, npz_dir)  (each instance, before its first inference job): radiogenomics.preprocess.process on
                            every condition, expert_only=True, exactly as g12.post._cond_one."""
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from .common import FatalError, beat, cfg, log, procs, shared
from .jobs import cond_plan
from .scans import abs_row, final_scans

IDENT = "1:1,2:2,3:3,4:4"


def _write(m, ref, f):
    import nibabel as nib
    if f.exists():
        return
    img = nib.Nifti1Image(m.astype(np.uint8), ref.affine, ref.header)
    img.set_data_dtype(np.uint8)
    tmp = f.with_name(f.name.replace(".nii.gz", f".part{os.getpid()}.nii.gz"))
    nib.save(img, str(tmp))
    os.replace(tmp, f)


def one(r, mask_dir, cond_dir, kinds_override=None):
    """r: abs_row of one examination. Returns (condition rows, summary rows). kinds_override: A0 only (development
    patients: the eligible-fold Stage 4 mask, as pass c)"""
    import nibabel as nib
    from radiogenomics.preprocess import parse_label_map, remap
    from g12.rq3masks import conditions
    R = cfg()["rq3"]
    sid = r["scan_id"]
    ex = nib.load(r["expert_mask"])
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(r["label_map"]))
    d = Path(cond_dir) / sid
    d.mkdir(parents=True, exist_ok=True)
    base = dict(base_scan=sid, patient_id=r["patient_id"], set=r["set"], visit=r["visit"], age=r.get("age"))
    _write(e, ex, d / "expert.nii.gz")
    rows = [dict(scan_id=f"{sid}__expert", condition="expert", mask_source="expert", **base)]
    summ = []
    kinds = []
    if r["set"] != "pdgm_pair":
        if r["eligible_source"]:
            kinds.append(("auto", ""))
        kinds.append(("indep", "indep_"))
    if kinds_override is not None:
        kinds = kinds_override
    for kind, prefix in kinds:
        f = Path(mask_dir) / sid / f"{kind}.nii.gz"
        if not f.exists():
            raise FatalError(f"{sid}: mask {kind} missing ({f})")
        a = np.rint(np.asanyarray(nib.load(str(f)).dataobj)).astype(np.uint8)
        conds, s = conditions(e, a, tuple(R["small_et_voxels"]), R["min_auto_et_voxels"])
        src = r["eligible_source"] if kind == "auto" else "indep"
        for name, m in conds.items():
            if name == "expert":
                continue
            cname = kind if name == "auto" else f"{prefix}{name}"
            _write(m, ex, d / f"{cname}.nii.gz")
            rows.append(dict(scan_id=f"{sid}__{cname}", condition=cname, mask_source=src, **base))
        summ.append(dict(scan_id=sid, patient_id=r["patient_id"], set=r["set"], visit=r["visit"], source=src,
                         mask=kind, **s))
    return rows, summ


def run(jid, out):
    ids = cond_plan()[jid]
    S = final_scans().set_index("scan_id")
    rows, summ = [], []
    n = procs(max(2, min(len(ids), (os.cpu_count() or 4) - 4)))
    with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn")) as ex:
        futs = [ex.submit(one, abs_row(S.loc[s].to_dict() | {"scan_id": s}), str(shared() / "masks"),
                          str(shared() / "conds")) for s in ids]
        for i, f in enumerate(as_completed(futs), 1):
            a, b = f.result()
            rows += a
            summ += b
            beat(f"{jid} {i}/{len(ids)}")
    pd.DataFrame(rows).sort_values("scan_id").to_csv(out / f"conditions_{jid}.csv", index=False)
    pd.DataFrame(summ).to_csv(out / f"errors_{jid}.csv", index=False)
    log(f"{jid}: {len(ids)} examinations, {len(rows)} conditions")


def all_conditions(jobs_dir):
    """every condition of the run (after every cond job is DONE); fatal if one is missing"""
    fs = [Path(jobs_dir) / j / f"conditions_{j}.csv" for j in cond_plan()]
    miss = [str(f) for f in fs if not f.exists()]
    if miss:
        raise FatalError(f"condition lists missing: {miss[:3]}")
    C = pd.concat([pd.read_csv(f) for f in fs], ignore_index=True).sort_values("scan_id").reset_index(drop=True)
    if C.scan_id.duplicated().any():
        raise FatalError("duplicated conditions")
    return C


# ------------------------------------------------------------------------------- npz (each instance, same code)
def _npz_one(r, cond_file, npz_dir):
    """written in a per-process folder, then renamed: an interrupted build never leaves a partial npz behind"""
    from radiogenomics.preprocess import process
    from g12.dataset import _prep
    rr = dict(r, expert_mask=str(cond_file), label_map=IDENT)
    tmp = Path(npz_dir) / f".tmp{os.getpid()}"
    P = {"work": {"cache": str(tmp), "masks": str(Path(npz_dir) / "no_auto"),
                  "manifest": str(Path(npz_dir) / "no_manifest" / "manifest.csv")}}
    f = tmp / f"{rr['scan_id']}.npz"
    if f.exists():
        f.unlink()
    process(rr, P, _prep(), expert_only=True)
    os.replace(f, Path(npz_dir) / f.name)
    return rr["scan_id"]


def build_npz(C, scans, cond_dir, npz_dir, jobs=None):
    """C: condition rows; scans: final_scans or a0 rows indexed by scan_id (with absolute paths via absfn)"""
    Path(npz_dir).mkdir(parents=True, exist_ok=True)
    todo = [r for r in C.to_dict("records") if not (Path(npz_dir) / f"{r['scan_id']}.npz").exists()]
    log(f"npz: {len(C) - len(todo)} ready, {len(todo)} to build")
    n = procs(jobs or max(2, (os.cpu_count() or 4) - 4))
    with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("spawn")) as ex:
        futs = []
        for r in todo:
            b = scans[r["base_scan"]]
            row = dict(b, scan_id=r["scan_id"])
            futs.append(ex.submit(_npz_one, row, Path(cond_dir) / r["base_scan"] / f"{r['condition']}.nii.gz",
                                  str(npz_dir)))
        for i, f in enumerate(as_completed(futs), 1):
            f.result()
            if i % 25 == 0:
                beat(f"npz {i}/{len(todo)}")
    return len(C)


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
