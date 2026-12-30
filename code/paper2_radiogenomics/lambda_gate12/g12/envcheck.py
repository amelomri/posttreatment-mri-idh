"""Phase 0 checks (first minutes of the run; any failure is FATAL) and the GPU memory calibration.

  env       every import used by any job, numpy compatible with all of them (the np.int failure that blocked TabPFN on
            Lambda came from an old system package: the venv is clean, without system site-packages), torch sees the
            GPU, nnU-Net v2 builds the network and loads every fold checkpoint
  inputs    SHA-256 of every uploaded input and of every development image / expert mask used
  disk      free space on the instance disk and on amel-filesystem vs the estimated need
  calibrate one forward/backward step per architecture at the real batch size and crop size: peak GPU memory and
            seconds per step (sets the number of parallel jobs)

  python -m g12.envcheck env|inputs|disk|calibrate|all
"""
import argparse
import hashlib
import importlib
import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import FatalError, cfg, env_path, inputs_dir, log, rh, run_dir, variant_config, write_json

IMPORTS = ["numpy", "scipy", "pandas", "sklearn", "nibabel", "SimpleITK", "yaml", "pyarrow", "torch", "monai",
           "nnunetv2", "dynamic_network_architectures", "batchgenerators", "acvl_utils", "skimage",
           "nnunetv2.inference.predict_from_raw_data", "nnunetv2.inference.export_prediction",
           "radiogenomics.data", "radiogenomics.models", "radiogenomics.losses", "radiogenomics.preprocess",
           "radiogenomics.nnunet_masks", "radiogenomics.regions", "radiogenomics.labels", "radiogenomics.clinical",
           "radiogenomics.engine", "monai.networks.nets",
           "g12.train", "g12.masks", "g12.evaluate", "g12.dataset", "g12.stats", "g12.sync", "g12.scheduler"]


def check_env(require_gpu=True):
    res = {}
    for m in IMPORTS:
        try:
            x = importlib.import_module(m)
            res[m] = getattr(x, "__version__", "ok")
        except Exception as e:
            raise FatalError(f"import {m} failed: {type(e).__name__}: {e}")
    import numpy as np
    import torch
    if not np.__version__.startswith("1.26"):
        raise FatalError(f"numpy {np.__version__}: the pinned version is 1.26.x")
    res["cuda"] = torch.cuda.is_available()
    if require_gpu:
        if not torch.cuda.is_available():
            raise FatalError("torch does not see a CUDA GPU")
        res["gpu"] = torch.cuda.get_device_name(0)
        res["gpu_total_gb"] = torch.cuda.get_device_properties(0).total_memory / 2**30
        x = torch.randn(256, 256, device="cuda")
        res["cuda_matmul_ok"] = bool(torch.isfinite(x @ x).all())
        with torch.autocast("cuda", dtype=torch.bfloat16):
            res["bf16_ok"] = bool(torch.isfinite((x @ x).float()).all())
    log("imports and GPU OK:", json.dumps({k: str(v) for k, v in res.items() if k in ("torch", "numpy", "nnunetv2",
                                                                                    "monai", "cuda", "gpu")}))
    return res


def check_nnunet():
    """the five fold checkpoints: SHA-256 vs inputs/nnunet_sha256.txt, then nnU-Net builds the network and loads
    each of them (strict) and runs one sliding-window step"""
    import torch
    folder = env_path("G12_NNUNET")
    want = {}
    for line in (inputs_dir() / "nnunet_sha256.txt").read_text().split("\n"):
        if line.strip():
            h, name = line.split()
            want[name] = h
    for name, h in want.items():
        p = folder / name
        if not p.exists():
            raise FatalError(f"nnU-Net checkpoint missing: {p}")
        got = sha_file(p)
        if got != h:
            raise FatalError(f"nnU-Net checkpoint {name}: SHA-256 {got} != {h}")
    from .masks import build
    m = build("M1")                     # all five folds loaded (strict)
    pred, params = m[0], m[5]
    x = torch.randn(5, 64, 64, 64)
    pred.network.load_state_dict(params[0])
    with torch.no_grad():
        y = pred.predict_sliding_window_return_logits(x)
    log(f"nnU-Net: 5 checkpoints verified and loaded; sliding window OK on {pred.device} {tuple(y.shape)}")
    return {"checkpoints": len(want)}


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def _verify_list(listfile, root, jobs=16):
    items = []
    for line in Path(listfile).read_text().split("\n"):
        if line.strip():
            h, name = line.split(None, 1)
            items.append((h, name.strip()))

    def one(it):
        h, name = it
        p = Path(root) / name
        if not p.exists():
            return name, "missing"
        return name, None if sha_file(p) == h else "SHA-256 differs"
    with ThreadPoolExecutor(jobs) as ex:
        bad = [(n, e) for n, e in ex.map(one, items) if e]
    return len(items), bad


def check_inputs():
    I = inputs_dir()
    n1, bad1 = _verify_list(I / "SHA256SUMS_inputs", I)
    if bad1:
        raise FatalError(f"inputs: {len(bad1)} of {n1} files missing or changed: {bad1[:5]}")
    n2, bad2 = _verify_list(I / "SHA256SUMS_dev_data", env_path("G12_DATA"))
    if bad2:
        raise FatalError(f"development images / masks: {len(bad2)} of {n2} files missing or changed: {bad2[:5]}")
    log(f"inputs verified: {n1} input files, {n2} development image / mask files (SHA-256)")
    return {"inputs": n1, "dev_files": n2}


def check_disk(n_scans):
    """need (GB): cache ~0.06 per examination; jobs ~0.05 per region-token / ResNet run, ~0.8 per multi-task run;
    masks ~0.01 per examination; logs. amel-filesystem holds a copy of everything except the cache."""
    n_runs = sum(len(g["seeds"]) for g in cfg()["phase2"]) * cfg()["n_folds"] + 2
    n_mt = next(len(g["seeds"]) for g in cfg()["phase2"] if g["variant"] == "multitask") * cfg()["n_folds"]
    need_jobs = 0.05 * (n_runs - n_mt) + 0.8 * n_mt + 0.01 * n_scans + 1.0
    need_local = 0.06 * n_scans + need_jobs + 15.0            # + the venv and the nnU-Net inputs
    need_local = rh("G12_DISK_NEED_GB", need_local)            # rehearsal only (the Mac disk holds 3 runs + swap)
    need_persist = need_jobs * 1.2
    loc = shutil.disk_usage(run_dir()).free / 2**30
    per = shutil.disk_usage(env_path("G12_PERSIST")).free / 2**30
    r = dict(local_free_gb=round(loc, 1), local_need_gb=round(need_local, 1), persist_free_gb=round(per, 1),
             persist_need_gb=round(need_persist, 1))
    log("disk:", r)
    if loc < need_local:
        raise FatalError(f"instance disk: {loc:.0f} GB free, about {need_local:.0f} GB needed")
    if per < need_persist:
        raise FatalError(f"amel-filesystem: {per:.0f} GB free, about {need_persist:.0f} GB needed")
    return r


def fake_batch(bs, device):
    import torch
    from radiogenomics.regions import N_DESC, REGIONS
    from .dataset import _prep
    s = _prep()["crop"]["size"][0]
    reg = (torch.rand(bs, len(REGIONS), s, s, s, device=device) > 0.7).float()
    return dict(image=torch.randn(bs, 5, s, s, s, device=device), regions=reg,
                present=torch.ones(bs, len(REGIONS), dtype=torch.bool, device=device),
                desc=torch.randn(bs, len(REGIONS), N_DESC, device=device), age=torch.zeros(bs, 2, device=device),
                target=torch.zeros(bs, dtype=torch.long, device=device),
                allowed=torch.tensor([[1.0, 0, 0]] * bs, device=device), rot=torch.eye(3).repeat(bs, 1, 1).to(device),
                patient_id=[f"P{i // 2}" for i in range(bs)])


def calibrate(device=None, steps=4):
    """peak GPU memory and seconds per training step for each architecture (the scheduler's memory estimates)"""
    import torch
    from radiogenomics.losses import class_weights
    from radiogenomics.models import build_model
    from .dataset import model_folder
    from .train import make_loss
    dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
    if dev.type == "cuda":
        torch.backends.cudnn.benchmark = True
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
    out = {}
    reps = {"region_token": "armC", "imaging_only": "imaging_only", "resnet18": "resnet18", "multitask": "multitask"}
    for name, v in reps.items():
        vc = variant_config(v)
        bs = vc["train"]["batch_size"]
        model = build_model(vc, model_folder()).to(dev)
        opt = torch.optim.AdamW(model.parameters(), lr=1e-4)
        b = fake_batch(bs, dev)
        w = class_weights([0, 1, 2] * 3, balanced_idh=True)
        if dev.type == "cuda":
            torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats()
        t = []
        for _ in range(steps):
            t0 = time.time()
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                o = model(b)
            loss, _ = make_loss(vc, o, b, b, w)
            opt.zero_grad(); loss.backward(); opt.step()
            if dev.type == "cuda":
                torch.cuda.synchronize()
            t.append(time.time() - t0)
        peak = torch.cuda.max_memory_allocated() / 2**30 if dev.type == "cuda" else float("nan")
        if dev.type == "mps":
            peak = torch.mps.driver_allocated_memory() / 2**30
        out[name] = dict(peak_gb=round(peak, 2), sec_per_step=round(min(t[1:] or t), 3),
                         params_m=round(sum(p.numel() for p in model.parameters()) / 1e6, 2), batch_size=bs)
        log(f"calibration {name}: {out[name]}")
        del model, opt, o, loss
        if dev.type == "cuda":
            torch.cuda.empty_cache()
    write_json(run_dir() / "calibration.json", dict(device=str(dev), archs=out, written=time.strftime("%F %T")))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["env", "inputs", "disk", "calibrate", "nnunet", "all"])
    ap.add_argument("--no-gpu", action="store_true")
    ap.add_argument("--device")
    a = ap.parse_args()
    if a.what in ("env", "all"):
        check_env(require_gpu=not a.no_gpu)
    if a.what in ("nnunet", "all"):
        check_nnunet()
    if a.what in ("inputs", "all"):
        check_inputs()
    if a.what in ("disk", "all"):
        from . import inputs
        check_disk(len(inputs.scans()))
    if a.what in ("calibrate", "all"):
        calibrate(a.device)


if __name__ == "__main__":
    main()
