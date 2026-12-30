"""A2: deterministic inference (rule B, amendment B; frozen g12.detinf.deterministic + g12.detinf.predict) of every
condition by ONE fold model. Held-out and external patients are scored by all 15 fold models of each final model
(5 folds x 3 seeds); the final probability (mean of the 15) is formed in Phase B. No label is read: ScanSet gets an
empty label dictionary (the target is not used by the forward pass).
  python -m fin.a2_infer <job id> <job folder>      job id infer__<variant>__f<k>_s<s>
Before loading, the checkpoint's SHA-256 must equal inputs_final/checkpoints_sha256.json (fatal otherwise).
Outputs: pred_<job>.csv (scan_id, p_mut, p0, p1, p2, condition, base_scan, patient_id, set, visit, mask_source,
variant, fold, seed), floor_<job>.csv (12 rows re-run in reverse order), settings_<job>.json."""
import os

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
import sys
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .common import FatalError, beat, cfg, env_path, home, inputs, local, log, read_json, sha256, shared, write_json


def variant_config(v):
    """arm A, arm C, robust, imaging-only: the frozen g12.common.variant_config (amend.yaml). Multi-task: the same
    construction with the Gates 1-2 override (inputs_final/gate12.yaml, SHA-256 in the final lock)."""
    from g12 import common as G
    if v != cfg()["multitask"]["variant"]:
        return G.variant_config(v)
    import yaml
    m = G.project_yaml("model.yaml")
    base = {k: x for k, x in m.items() if k != "variants"}
    g = yaml.safe_load((inputs() / "gate12.yaml").read_text())
    return G.deep_merge(G.deep_merge(base, g["common"]), g["variants"][v])


def load_net(v, k, s, dev):
    from radiogenomics.models import build_model
    from g12.dataset import model_folder
    M = read_json(inputs() / "models_final.json")[v][f"f{k}_s{s}"]
    f = home() / M["path"] / "best.pt"
    got = sha256(f)
    if got != M["sha256"]:
        raise FatalError(f"{v} f{k}_s{s}: best.pt SHA-256 {got[:16]} != recorded {M['sha256'][:16]}")
    m = build_model(variant_config(v), model_folder())
    m.load_state_dict(torch.load(f, map_location="cpu", weights_only=False)["model"])   # strict
    return m.to(dev).eval(), str(f), got


def score(C, v, k, s, npz_dir, dev, floor=True):
    from radiogenomics.data import ScanSet
    from g12.dataset import _prep
    from g12.detinf import predict
    m, f, h = load_net(v, k, s, dev)
    ds = ScanSet(C, {}, str(npz_dir), _prep(), "expert", train=False)
    p = predict(m, ds, dev).merge(C, on="scan_id").assign(variant=v, fold=k, seed=s, checkpoint_sha256=h)
    F = None
    if floor:
        D = cfg()
        rng = np.random.default_rng([D["floor_seed"], k, s, zlib.crc32(v.encode())])
        n = min(D["floor_rows_per_model"], len(C))
        ix = sorted(rng.choice(len(C), n, replace=False).tolist(), reverse=True)
        p2 = predict(m, ScanSet(C.iloc[ix].reset_index(drop=True), {}, str(npz_dir), _prep(), "expert"), dev)
        F = p2.merge(p[["scan_id", "p_mut"]], on="scan_id", suffixes=("_repeat", ""))
        F = F.assign(variant=v, fold=k, seed=s, abs_diff=(F.p_mut - F.p_mut_repeat).abs())
    del m
    torch.cuda.empty_cache() if dev.type == "cuda" else None
    return p, F


def device():
    from g12.train import device as d
    return d()


def run(jid, out, C):
    from g12.detinf import deterministic, settings
    _, v, fs = jid.split("__")
    k, s = int(fs.split("_")[0][1:]), int(fs.split("_")[1][1:])
    if v == cfg()["multitask"]["variant"]:
        C = C[(C.set == "alptdg_heldout") & (C.condition == "expert") & (C.visit == 1)].reset_index(drop=True)
    deterministic()
    dev = device()
    write_json(out / f"settings_{jid}.json", settings(dev))
    p, F = score(C, v, k, s, local() / "npz", dev)
    p.to_csv(out / f"pred_{jid}.csv", index=False)
    F.to_csv(out / f"floor_{jid}.csv", index=False)
    log(f"{jid}: {len(p)} predictions; repeat max |diff| {F.abs_diff.max():.2e}")
    beat(jid)
    if F.abs_diff.max() > cfg()["floor_tolerance"]:
        raise FatalError(f"{jid}: repeated pass not reproducible (max |diff| {F.abs_diff.max():.3e})")


def prepare():
    """every condition of the run; the npz of each is built on THIS instance's disk once (same code on every
    instance: radiogenomics.preprocess.process from the shared condition masks), then reused by every model"""
    from .conds import all_conditions, build_npz
    from .scans import abs_row, final_scans
    C = all_conditions(shared() / "jobs")
    S = final_scans()
    base = {r["scan_id"]: abs_row(r) for r in S.to_dict("records")}
    build_npz(C, base, shared() / "conds", local() / "npz")
    return C


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]), prepare())
