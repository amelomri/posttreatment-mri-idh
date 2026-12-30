"""Preprocessing and the training dataset.

build_cache(): one preprocessed crop per development examination, with radiogenomics.preprocess.process (the same
code and settings as Gate 0: RAS, 1 mm, subtraction channel, z-score in the brain, expert mask, crop with margin),
expert masks only. Then the deterministic part of data.ScanSet (regions, absent flags, descriptors, crop box, resize
to 128^3) is computed ONCE per examination with ScanSet itself and stored (tensors_<scan>.npz, image float16). With
expert masks (all Gate 1/2 runs) this is exactly what ScanSet computes at every draw; training only adds the random
augmentation (flips, intensity, rotation on the GPU) on top, with ScanSet._augment.
"""
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import torch

from .common import FatalError, PROJECT, env_path, heartbeat, log, project_yaml, rh

PREP = None


def _prep():
    global PREP
    if PREP is None:
        PREP = project_yaml("preprocessing.yaml")
        c = rh("G12_CROP", 0)                   # rehearsal only (CPU): smaller crop, same code path
        if c:
            PREP["crop"]["size"] = [c, c, c]
    return PREP


def cache_dir():
    return env_path("G12_CACHE")


def _abs_row(r, data_root):
    d = dict(r)
    for k in ("t1n", "t1c", "t2w", "t2f", "expert_mask"):
        d[k] = str(Path(data_root) / d[k])
    d["brain_mask"] = None
    return d


def _worker_init():
    """one thread per worker (28 workers on 30 cores)"""
    import torch
    torch.set_num_threads(1)


def _process_one(row, data_root, cdir):
    if os.environ.get("G12_FAKE_HANG_CACHE") and os.environ.get("G12_REHEARSAL") == "1":
        import time
        time.sleep(10 ** 6)                      # rehearsal only: a frozen preprocessing worker
    from radiogenomics.preprocess import process
    from radiogenomics.data import ScanSet
    import pandas as pd
    C = _prep()
    P = {"work": {"cache": str(cdir / "npz"), "masks": str(cdir / "no_auto_masks"),
                  "manifest": str(cdir / "no_manifest" / "manifest.csv")}}   # no brats_overlap.csv next to it
    sid = row["scan_id"]
    process(_abs_row(row, data_root), P, C, expert_only=True)
    out = cdir / "tensors" / f"{sid}.npz"
    if not out.exists():
        rows = pd.DataFrame([{"scan_id": sid, "patient_id": row["patient_id"], "age": row.get("age")}])
        ds = ScanSet(rows, {}, P["work"]["cache"], C, "expert", train=False)
        s = ds[0]
        tmp = out.with_name(out.name + ".tmp.npz")
        np.savez(tmp, image=s["image"].numpy().astype(np.float16), regions=s["regions"].numpy().astype(np.uint8),
                 present=s["present"].numpy(), desc=s["desc"].numpy(), scale=np.float32(s["scale"]))
        os.replace(tmp, out)
    return sid


def build_cache(rows, jobs):
    """rows: DataFrame of dev_scans (+ age). Idempotent: existing tensors are kept."""
    data_root = env_path("G12_DATA")
    cdir = cache_dir()
    (cdir / "tensors").mkdir(parents=True, exist_ok=True)
    (cdir / "npz").mkdir(parents=True, exist_ok=True)
    todo = [r for r in rows.to_dict("records") if not (cdir / "tensors" / f"{r['scan_id']}.npz").exists()]
    log(f"cache: {len(rows) - len(todo)} examinations ready, {len(todo)} to build with {jobs} processes")
    failed = []
    # "spawn": every worker is a fresh Python process (the macOS default, used by every rehearsal). The Linux default
    # ("fork") copies the main process with its PyTorch / OpenMP thread state, and the workers deadlocked at their first
    # PyTorch operation on the A100 instance (run stage6_20261130_1143, 2026-11-30).
    with ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("spawn"), initializer=_worker_init) as ex:
        futs = {ex.submit(_process_one, r, str(data_root), cdir): r["scan_id"] for r in todo}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                f.result()
            except Exception as e:
                failed.append((futs[f], f"{type(e).__name__}: {e}"))
            heartbeat()
            if i % 50 == 0:
                log(f"cache: {i}/{len(todo)}")
    if failed:
        raise FatalError(f"preprocessing failed for {len(failed)} examinations: {failed[:5]}")
    return len(rows)


class FastSet(torch.utils.data.Dataset):
    """data.ScanSet with the deterministic part precomputed (expert masks): same dictionary per item"""

    def __init__(self, rows, labels, train=False, aug=None, seed=0):
        from radiogenomics.data import ScanSet
        self.rows = rows.reset_index(drop=True)
        self.labels = labels
        self.train = train
        self.seed = seed
        self.epoch = 0
        self.patients = self.rows.patient_id.tolist()
        self.dir = cache_dir() / "tensors"
        self._aug = ScanSet(self.rows.head(0), {}, "", _prep(), "expert", train=train, aug=aug or {}, seed=seed)
        missing = [s for s in self.rows.scan_id if not (self.dir / f"{s}.npz").exists()]
        if missing:
            raise FatalError(f"{len(missing)} examinations have no preprocessed tensors (e.g. {missing[:3]})")

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        import pandas as pd
        from radiogenomics.clinical import AGE_MEAN, AGE_SD
        r = self.rows.iloc[i]
        info = torch.utils.data.get_worker_info()
        rng = np.random.default_rng([self.seed, self.epoch, i, info.id if info else 0])
        with np.load(self.dir / f"{r.scan_id}.npz") as z:
            img = torch.from_numpy(z["image"].astype(np.float32))
            reg = torch.from_numpy(z["regions"].astype(np.float32))
            present, desc, scale = z["present"], z["desc"], float(z["scale"])
        rot = torch.eye(3)
        if self.train:
            img, reg, rot = self._aug._augment(img, reg, rng)
        cls, allowed = self.labels.get(r.patient_id, (-2, np.zeros(3, np.float32)))
        age = pd.to_numeric(pd.Series([r.get("age")]), errors="coerce").iloc[0]
        age = torch.tensor([0.0, 1.0] if not np.isfinite(age) else [(age - AGE_MEAN) / AGE_SD, 0.0],
                           dtype=torch.float32)
        return dict(image=img, age=age, regions=reg, present=torch.from_numpy(np.asarray(present)),
                    desc=torch.from_numpy(np.asarray(desc)), target=torch.tensor(cls),
                    allowed=torch.from_numpy(np.asarray(allowed, np.float32)),
                    scale=torch.tensor(scale, dtype=torch.float32), scan_id=r.scan_id, patient_id=r.patient_id,
                    mask_source="expert", rot=rot)


def model_folder():
    """plans.json / dataset.json of the segmentation models (the architecture of the region-token encoder and of the
    multi-task U-Net; random initialisation: no checkpoint is read)"""
    return str(PROJECT / "models" / "nnunet_v1")


# ------------------------------------------------------------------------------------------- final stage (robust)
def robust_dir():
    return cache_dir() / "robust_npz"


def _robust_one(row, data_root, mdir, cdir):
    from radiogenomics.preprocess import process
    C = _prep()
    sid = row["scan_id"]
    src = Path(mdir) / sid
    link = cdir / "masks_view" / sid            # the layout process() expects: M1_ens + M2_f0..4 in one folder
    link.mkdir(parents=True, exist_ok=True)
    for k in range(5):
        f = src / f"M2_f{k}.nii.gz"
        if not f.exists():
            raise FileNotFoundError(f"{sid}: fold mask M2_f{k} missing")
        t = link / f.name
        if not t.exists():
            os.symlink(f, t)
    m1 = link / "M1_ens.nii.gz"                 # M1 is never drawn by the 'sample' mode; a link to M2_f0 only satisfies
    if not m1.exists():                         # process()'s file check (the crop = union of all masks is unchanged)
        os.symlink(src / "M2_f0.nii.gz", m1)
    P = {"work": {"cache": str(robust_dir()), "masks": str(cdir / "masks_view"),
                  "manifest": str(cdir / "no_manifest" / "manifest.csv")}}
    process(_abs_row(row, data_root), P, C, expert_only=False)
    return sid


def build_robust_cache(rows, masks_dir, jobs):
    """npz per development examination with the expert mask and the five fold-model masks (data.ScanSet 'sample' mode)"""
    data_root = env_path("G12_DATA")
    cdir = cache_dir()
    robust_dir().mkdir(parents=True, exist_ok=True)
    todo = [r for r in rows.to_dict("records") if not (robust_dir() / f"{r['scan_id']}.npz").exists()]
    log(f"robust cache: {len(rows) - len(todo)} examinations ready, {len(todo)} to build with {jobs} processes")
    failed = []
    with ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("spawn"), initializer=_worker_init) as ex:
        futs = {ex.submit(_robust_one, r, str(data_root), str(masks_dir), cdir): r["scan_id"] for r in todo}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                f.result()
            except Exception as e:
                failed.append((futs[f], f"{type(e).__name__}: {e}"))
            heartbeat()
    if failed:
        raise FatalError(f"robust cache failed for {len(failed)} examinations: {failed[:5]}")
    return len(rows)
