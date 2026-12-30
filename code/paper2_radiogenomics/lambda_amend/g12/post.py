"""Main run only, after every segmentation-robust run is finished (anywhere): RQ3 and XAI inference on the development
patients (out-of-fold: each patient is scored only by the models of its own outer fold, which never saw it).

  python -m g12.post rq3 --models <models.json> --out <job folder>
  python -m g12.post xai --models <models.json> --out <job folder>

models.json: {variant: {"f<k>_s<s>": <finished job folder on amel-filesystem>}} for armA (Gates 1-2 run) and robust.
RQ3: the 94 eligible patients (both examinations): conditions of g12/rq3masks.py from the expert mask and the Stage 4
automatic mask (G12_STAGE4_MASKS; its fold model must be the patient's eligible fold), each preprocessed exactly as an
expert mask (radiogenomics.preprocess + data.ScanSet 'expert' mode: the crop follows the condition's own mask). Check:
the 'expert' condition reproduces the stored out-of-fold probability of every model (fatal above the tolerance).
XAI: every development patient (visits of xai.visits), arm A models, each region token in turn replaced by the learned
absent-region token (present flag set to False); exploratory, reported only if the supervisors approve."""
import argparse
import json
import multiprocessing
import os
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .common import EXIT_FATAL, FatalError, cfg, env_path, heartbeat, log, now, read_json, variant_config, write_json
from . import inputs

IDENT = "1:1,2:2,3:3,4:4"


def load_models(models_json, variant):
    """{(fold, seed): job folder}, each verified: DONE, best.pt, audit without violation"""
    M = read_json(models_json)[variant]
    out = {}
    for key, d in M.items():
        d = Path(d)
        f, s = key.split("_")
        for need in ("DONE", "best.pt", "audit.json", "oof_predictions.csv"):
            if not (d / need).exists():
                raise FatalError(f"{variant} {key}: {need} missing in {d}")
        if read_json(d / "audit.json")["violation"]:
            raise FatalError(f"{variant} {key}: separation violation recorded in {d}")
        out[(int(f[1:]), int(s[1:]))] = d
    return out


def net(variant, job):
    from radiogenomics.models import build_model
    from .dataset import model_folder
    from .train import device
    m = build_model(variant_config(variant), model_folder())
    m.load_state_dict(torch.load(Path(job) / "best.pt", map_location="cpu", weights_only=False)["model"])
    return m.to(device()).eval()


def predict(model, loader, present_off=None):
    from radiogenomics.engine import to_device
    from .train import device
    dev = device()
    rows = []
    with torch.no_grad():
        for batch in loader:
            b = to_device(batch, dev)
            if present_off is not None:
                b["present"] = b["present"].clone()
                b["present"][:, present_off] = False
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                o = model(b)
            p = torch.softmax(o["logits"].float(), 1).cpu().numpy()
            for i, sid in enumerate(batch["scan_id"]):
                rows.append(dict(scan_id=sid, p_mut=float(p[i, 1] + p[i, 2])))
    return pd.DataFrame(rows)


def loader(ds, nw):
    from torch.utils.data import DataLoader
    from radiogenomics.data import collate
    from radiogenomics.engine import worker_init
    return DataLoader(ds, batch_size=4, shuffle=False, num_workers=nw, collate_fn=collate, worker_init_fn=worker_init,
                      multiprocessing_context="spawn" if nw > 0 else None)


# ----------------------------------------------------------------------------------------------------------- RQ3
def _cond_one(row, data_root, s4, out_dir, npz_dir):
    import nibabel as nib
    from radiogenomics.preprocess import parse_label_map, process, remap
    from .dataset import _abs_row, _prep
    from .rq3masks import conditions
    R = cfg()["rq3"]
    sid = row["scan_id"]
    ex = nib.load(str(Path(data_root) / row["expert_mask"]))
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(row["label_map"]))
    a = np.rint(np.asanyarray(nib.load(str(Path(s4) / sid / "auto.nii.gz")).dataobj)).astype(np.uint8)
    conds, summ = conditions(e, a, tuple(R["small_et_voxels"]), R["min_auto_et_voxels"])
    d = Path(out_dir) / sid
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, m in conds.items():
        f = d / f"{name}.nii.gz"
        if not f.exists():
            img = nib.Nifti1Image(m.astype(np.uint8), ex.affine, ex.header)
            img.set_data_dtype(np.uint8)
            nib.save(img, str(f))
        r = dict(row, scan_id=f"{sid}__{name}", expert_mask=str(f), label_map=IDENT)
        P = {"work": {"cache": str(npz_dir), "masks": str(Path(npz_dir) / "no_auto"),
                      "manifest": str(Path(npz_dir) / "no_manifest" / "manifest.csv")}}
        process(_abs_row(r, data_root), P, _prep(), expert_only=True)
        rows.append(dict(scan_id=f"{sid}__{name}", base_scan=sid, condition=name, patient_id=row["patient_id"],
                         visit=row["visit"], fold=row["fold"], age=row.get("age")))
    return rows, dict(scan_id=sid, patient_id=row["patient_id"], visit=row["visit"], fold=row["fold"], **summ)


def rq3(models_json, out):
    from radiogenomics.data import ScanSet
    from .dataset import _prep, cache_dir
    R = cfg()["rq3"]
    S = inputs.scans()
    E = inputs.eligibility()
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    if not os.environ.get("G12_REHEARSAL") and E.patient_id.nunique() != R["expected_patients"]:
        raise FatalError(f"{E.patient_id.nunique()} eligible patients (expected {R['expected_patients']})")
    s4 = env_path("G12_STAGE4_MASKS")
    want = dict(zip(E.patient_id, E.folds_seen.map(inputs.mask_source)))
    from .jobs import folds
    S = S[S.patient_id.isin(want) & S.fold.isin(folds())].reset_index(drop=True)   # all folds (rehearsal: subset)
    for r in S.itertuples():                       # the automatic mask must come from the patient's eligible fold
        info = read_json(s4 / r.scan_id / "info.json")
        if info["source"] != want[r.patient_id] or info.get("tta"):
            raise FatalError(f"{r.scan_id}: Stage 4 mask from {info['source']} (eligible: {want[r.patient_id]})")
    npz = cache_dir() / "rq3_npz"
    npz.mkdir(parents=True, exist_ok=True)
    rows, errs = [], []
    nproc = max(2, (os.cpu_count() or 4) - 2)
    with ProcessPoolExecutor(nproc, mp_context=multiprocessing.get_context("spawn")) as ex:
        futs = [ex.submit(_cond_one, r, str(env_path("G12_DATA")), str(s4), str(out / "masks"), str(npz))
                for r in S.to_dict("records")]
        for f in as_completed(futs):
            a, b = f.result()
            rows += a
            errs.append(b)
            heartbeat()
    C = pd.DataFrame(rows).sort_values("scan_id").reset_index(drop=True)
    pd.DataFrame(errs).sort_values("scan_id").to_csv(out / "rq3_errors.csv", index=False)
    C.to_csv(out / "rq3_conditions.csv", index=False)
    log(f"rq3: {len(S)} examinations, {len(C)} conditions")
    lab = inputs.labels("true")
    preds, checks = [], []
    for v in R["models"]:
        for (k, s), job in sorted(load_models(models_json, v).items()):
            Ck = C[C.fold == k].reset_index(drop=True)
            if Ck.empty:
                continue
            ds = ScanSet(Ck, lab, str(npz), _prep(), "expert", train=False)
            p = predict(net(v, job), loader(ds, 4)).merge(Ck, on="scan_id")
            p = p.assign(variant=v, seed=s, model_job=str(job))
            preds.append(p)
            oof = pd.read_csv(Path(job) / "oof_predictions.csv")
            oof = oof.assign(p_ref=oof.p1 + oof.p2)[["scan_id", "p_ref"]]
            chk = p[p.condition == "expert"].merge(oof, left_on="base_scan", right_on="scan_id")
            d = float((chk.p_mut - chk.p_ref).abs().max()) if len(chk) else float("nan")
            checks.append(dict(variant=v, fold=k, seed=s, n=len(chk), max_abs_diff=d))
            log(f"rq3 {v} f{k}_s{s}: {len(p)} predictions; expert vs stored out-of-fold max |diff| {d:.4f}")
            heartbeat()
    P = pd.concat(preds, ignore_index=True)
    P.to_csv(out / "rq3_predictions.csv", index=False)
    K = pd.DataFrame(checks)
    K.to_csv(out / "rq3_expert_check.csv", index=False)
    bad = K[~(K.max_abs_diff <= R["expert_check_tolerance"])]
    if len(bad):
        raise FatalError(f"rq3: the expert condition does not reproduce the stored out-of-fold probabilities:\n{bad}")


# ----------------------------------------------------------------------------------------------------------- XAI
def xai(models_json, out):
    from radiogenomics.regions import REGIONS
    from .dataset import FastSet
    X = cfg()["xai"]
    S = inputs.scans()
    S = S[S.visit.isin(X["visits"])].reset_index(drop=True)
    lab = inputs.labels("true")
    rows = []
    for (k, s), job in sorted(load_models(models_json, X["model"]).items()):
        Sk = S[S.fold == k].reset_index(drop=True)
        dl = loader(FastSet(Sk, lab, train=False, seed=s), 4)
        m = net(X["model"], job)
        base = predict(m, dl).rename(columns={"p_mut": "p_full"})
        for j, reg in enumerate(REGIONS):
            p = predict(m, dl, present_off=j).rename(columns={"p_mut": "p_ablated"})
            rows.append(base.merge(p, on="scan_id").assign(region=reg, fold=k, seed=s))
        heartbeat()
        log(f"xai f{k}_s{s}: {len(Sk)} examinations x {len(REGIONS)} regions")
    A = pd.concat(rows, ignore_index=True).merge(S[["scan_id", "patient_id", "visit"]], on="scan_id")
    A.to_csv(out / "xai_region_ablation.csv", index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["rq3", "xai"])
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from .lock import verify
    verify(require=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "DONE").exists():
        return
    try:
        (rq3 if a.what == "rq3" else xai)(a.models, out)
        write_json(out / "metrics.json", dict(finished=now(), what=a.what))
        (out / "DONE").write_text(now() + "\n")
    except FatalError as e:
        print(e, flush=True)
        sys.exit(EXIT_FATAL)
    except Exception:
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
