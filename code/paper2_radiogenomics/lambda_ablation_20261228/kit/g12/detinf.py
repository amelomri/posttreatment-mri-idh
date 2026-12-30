"""Amendment B: deterministic re-inference of the development deep-model analyses (DRAFT amendment of 2026-12-03).
Every probability of a mask comparison comes from ONE pass with fixed settings: eval mode, float32 (no autocast),
TF32 off, cuDNN deterministic and no autotuning, deterministic algorithms, batch size 1. All conditions (expert mask of
every development examination; automatic mask and single corrections of the 94 eligible patients) go through the same
path (radiogenomics.preprocess + data.ScanSet 'expert' mode on a condition NIfTI). A repeated pass on a sample measures
the numerical floor. Development patients only; each patient scored only by the fold models of its own outer fold.

  python -m g12.detinf --models <models.json> --variant <ablation> --scope eligible|independent --out <job folder>
Ablation kit (AMENDMENT_ablation_20261228.md): one variant and one mask source per job (--variant, --scope) instead of
the model list of the configuration and the G12_INDEP_MASKS switch; everything else as amendment B. Every row of
detinf_predictions.csv is ONE fit (variant, fold, seed, model_job): no mean over seeds is taken here.
Outputs: detinf_predictions.csv, detinf_floor.csv, detinf_vs_stored.csv, detinf_settings.json."""
import os

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")      # required by deterministic cuBLAS; before CUDA init
import argparse
import multiprocessing
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .common import EXIT_FATAL, FatalError, cfg, env_path, heartbeat, log, now, read_json, rehearsal, rh, write_json
from . import inputs


def deterministic():
    torch.use_deterministic_algorithms(True)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.set_float32_matmul_precision("highest")


def settings(dev):
    return dict(torch=torch.__version__, cuda=torch.version.cuda, cudnn=torch.backends.cudnn.version(),
                device=str(dev), gpu=torch.cuda.get_device_name(0) if dev.type == "cuda" else "cpu",
                deterministic_algorithms=torch.are_deterministic_algorithms_enabled(),
                cudnn_deterministic=torch.backends.cudnn.deterministic, cudnn_benchmark=torch.backends.cudnn.benchmark,
                tf32_matmul=torch.backends.cuda.matmul.allow_tf32, tf32_cudnn=torch.backends.cudnn.allow_tf32,
                autocast=False, dtype="float32", batch_size=1, written=now())


def _expert_one(row, data_root, out_dir, npz_dir):
    """expert-mask condition of an examination without RQ3 conditions (same path as every other condition)"""
    import nibabel as nib
    from radiogenomics.preprocess import parse_label_map, process, remap
    from .dataset import _abs_row, _prep
    sid = row["scan_id"]
    ex = nib.load(str(Path(data_root) / row["expert_mask"]))
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(row["label_map"]))
    d = Path(out_dir) / sid
    d.mkdir(parents=True, exist_ok=True)
    f = d / "expert.nii.gz"
    if not f.exists():
        img = nib.Nifti1Image(e.astype(np.uint8), ex.affine, ex.header)
        img.set_data_dtype(np.uint8)
        nib.save(img, str(f))
    r = dict(row, scan_id=f"{sid}__expert", expert_mask=str(f), label_map="1:1,2:2,3:3,4:4")
    P = {"work": {"cache": str(npz_dir), "masks": str(Path(npz_dir) / "no_auto"),
                  "manifest": str(Path(npz_dir) / "no_manifest" / "manifest.csv")}}
    process(_abs_row(r, data_root), P, _prep(), expert_only=True)
    return [dict(scan_id=f"{sid}__expert", base_scan=sid, condition="expert", patient_id=row["patient_id"],
                 visit=row["visit"], fold=row["fold"], age=row.get("age"))], None


def _indep_one(row, data_root, indep_dir, out_dir, npz_dir):
    """amendment A in the same pass: the independent model's mask and its single corrections (prefix indep_)"""
    import nibabel as nib
    from radiogenomics.preprocess import parse_label_map, process, remap
    from .dataset import _abs_row, _prep
    from .rq3masks import conditions
    R = cfg()["rq3"]
    sid = row["scan_id"]
    ex = nib.load(str(Path(data_root) / row["expert_mask"]))
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(row["label_map"]))
    a = np.rint(np.asanyarray(nib.load(str(Path(indep_dir) / sid / "indep.nii.gz")).dataobj)).astype(np.uint8)
    conds, summ = conditions(e, a, tuple(R["small_et_voxels"]), R["min_auto_et_voxels"])
    d = Path(out_dir) / sid
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, m in conds.items():
        if name == "expert":
            continue
        name = "indep" if name == "auto" else f"indep_{name}"
        f = d / f"{name}.nii.gz"
        if not f.exists():
            img = nib.Nifti1Image(m.astype(np.uint8), ex.affine, ex.header)
            img.set_data_dtype(np.uint8)
            nib.save(img, str(f))
        r = dict(row, scan_id=f"{sid}__{name}", expert_mask=str(f), label_map="1:1,2:2,3:3,4:4")
        P = {"work": {"cache": str(npz_dir), "masks": str(Path(npz_dir) / "no_auto"),
                      "manifest": str(Path(npz_dir) / "no_manifest" / "manifest.csv")}}
        process(_abs_row(r, data_root), P, _prep(), expert_only=True)
        rows.append(dict(scan_id=f"{sid}__{name}", base_scan=sid, condition=name, patient_id=row["patient_id"],
                         visit=row["visit"], fold=row["fold"], age=row.get("age")))
    return rows, dict(scan_id=sid, patient_id=row["patient_id"], visit=row["visit"], fold=row["fold"], source="indep",
                      **summ)


def predict(model, ds, dev, present_off=None):
    from torch.utils.data import DataLoader
    from radiogenomics.data import collate
    from radiogenomics.engine import to_device
    dl = DataLoader(ds, batch_size=1, shuffle=False, num_workers=4 if dev.type == "cuda" else 0, collate_fn=collate,
                    multiprocessing_context="spawn" if dev.type == "cuda" else None)
    out = []
    with torch.no_grad():
        for b in dl:
            x = to_device(b, dev)
            if present_off is not None:
                x["present"] = x["present"].clone()
                x["present"][:, present_off] = False
            p = torch.softmax(model(x)["logits"].float(), 1).cpu().numpy()[0]
            out.append(dict(scan_id=b["scan_id"][0], p_mut=float(p[1] + p[2]),       # 3-class head (J): wildtype,
                            p0=float(p[0]), p1=float(p[1]), p2=float(p[2])))       # mutant intact, mutant codeleted
    return pd.DataFrame(out)


def run(models_json, out, variant=None, scope_arg=None):
    from radiogenomics.data import ScanSet
    from radiogenomics.models import build_model
    from radiogenomics.regions import REGIONS
    from .common import variant_config
    from .dataset import _prep, cache_dir, model_folder
    from .jobs import folds
    from .post import _cond_one, load_models
    from .train import device
    D = cfg()["detinf"]
    deterministic()
    dev = device()
    write_json(out / "detinf_settings.json", settings(dev))
    S = inputs.scans()
    S = S[S.fold.isin(folds()) & S.visit.isin([1, 2])].reset_index(drop=True)
    E = inputs.eligibility()
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    n_reh = rh("G12_DETINF_PATIENTS", 0)               # rehearsal only: the first N eligible patients of the folds
    if n_reh:
        keep = sorted(set(E.patient_id) & set(S.patient_id))[:n_reh]
        S = S[S.patient_id.isin(keep)].reset_index(drop=True)
        log(f"REHEARSAL: detinf restricted to {len(keep)} patients ({len(S)} examinations)")
    want = dict(zip(E.patient_id, E.folds_seen.map(inputs.mask_source)))
    for r in S[S.patient_id.isin(want)].itertuples():       # automatic mask from the patient's eligible fold only
        info = read_json(env_path("G12_STAGE4_MASKS") / r.scan_id / "info.json")
        if info["source"] != want[r.patient_id] or info.get("tta"):
            raise FatalError(f"{r.scan_id}: Stage 4 mask from {info['source']} (eligible: {want[r.patient_id]})")
    npz = cache_dir() / "detinf_npz"
    npz.mkdir(parents=True, exist_ok=True)
    s4, data = str(env_path("G12_STAGE4_MASKS")), str(env_path("G12_DATA"))
    rows, errs = [], []
    ind = os.environ.get("G12_INDEP_MASKS")              # independent-model masks (amendment A)
    if scope_arg == "eligible":                        # ablation kit: the scope is given per job
        ind = None
    elif scope_arg == "independent" and not ind:
        raise FatalError("--scope independent but G12_INDEP_MASKS is not set")
    scope = "independent" if ind else "eligible"       # two passes, each comparison inside one pass (section B):
    log(f"detinf scope: {scope}")                      #  eligible: expert + eligible-fold automatic + corrections + ablation
    with ProcessPoolExecutor(max(2, (os.cpu_count() or 4) - 2), mp_context=multiprocessing.get_context("spawn")) as ex:
        if scope == "eligible":
            futs = [ex.submit(_cond_one, r, data, s4, str(out / "masks"), str(npz)) if r["patient_id"] in set(E.patient_id)
                    else ex.submit(_expert_one, r, data, str(out / "masks"), str(npz)) for r in S.to_dict("records")]
        else:                                          #  independent: expert + independent mask + its corrections
            futs = [ex.submit(_expert_one, r, data, str(out / "masks"), str(npz)) for r in S.to_dict("records")]
            futs += [ex.submit(_indep_one, r, data, ind, str(out / "masks"), str(npz)) for r in S.to_dict("records")]
        for f in as_completed(futs):
            a, b = f.result()
            rows += a
            errs += [b] if b else []
            heartbeat()
    C = pd.DataFrame(rows).sort_values("scan_id").reset_index(drop=True)
    C.to_csv(out / "detinf_conditions.csv", index=False)
    pd.DataFrame(errs).to_csv(out / "detinf_errors.csv", index=False)
    log(f"detinf: {len(S)} examinations, {len(C)} conditions")
    lab = inputs.labels("true")
    preds, abl, floor, stored = [], [], [], []
    rng = np.random.default_rng(D["floor_seed"])
    for v in ([variant] if variant else D["models"]):
        for (k, s), job in sorted(load_models(models_json, v).items()):
            Ck = C[C.fold == k].reset_index(drop=True)
            if Ck.empty:
                continue
            m = build_model(variant_config(v), model_folder())
            m.load_state_dict(torch.load(Path(job) / "best.pt", map_location="cpu", weights_only=False)["model"])
            m = m.to(dev).eval()
            ds = ScanSet(Ck, lab, str(npz), _prep(), "expert", train=False)
            p = predict(m, ds, dev).merge(Ck, on="scan_id").assign(variant=v, seed=s, model_fold=k, model_job=str(job))
            preds.append(p)
            n = min(D["floor_rows_per_model"], len(Ck))      # repeated pass on a sample, reverse order
            ix = sorted(rng.choice(len(Ck), n, replace=False).tolist(), reverse=True)
            p2 = predict(m, ScanSet(Ck.iloc[ix].reset_index(drop=True), lab, str(npz), _prep(), "expert"), dev)
            f = p2.merge(p[["scan_id", "p_mut"]], on="scan_id", suffixes=("_repeat", ""))
            floor.append(f.assign(variant=v, fold=k, seed=s, abs_diff=(f.p_mut - f.p_mut_repeat).abs()))
            o = pd.read_csv(Path(job) / "oof_predictions.csv")
            o = o.assign(p_stored=o.p1 + o.p2)[["scan_id", "p_stored"]]
            stored.append(p[p.condition == "expert"].merge(o, left_on="base_scan", right_on="scan_id",
                                                             suffixes=("", "_o")).assign(variant=v, seed=s))
            if v in D["ablation_models"] and scope == "eligible":     # region ablation: eligible pass only
                Xk = Ck[(Ck.condition == "expert") & Ck.visit.isin(cfg()["xai"]["visits"])].reset_index(drop=True)
                dsx = ScanSet(Xk, lab, str(npz), _prep(), "expert", train=False)
                base = p[["scan_id", "p_mut"]].rename(columns={"p_mut": "p_full"})
                for j, reg in enumerate(REGIONS):
                    a = predict(m, dsx, dev, present_off=j).rename(columns={"p_mut": "p_ablated"})
                    abl.append(a.merge(base, on="scan_id").merge(Xk[["scan_id", "patient_id", "visit"]], on="scan_id")
                               .assign(region=reg, variant=v, fold=k, seed=s))
            log(f"detinf {v} f{k}_s{s}: {len(p)} predictions; repeat max |diff| {floor[-1].abs_diff.max():.2e}")
            heartbeat()
    pd.concat(preds).to_csv(out / "detinf_predictions.csv", index=False)
    if abl:
        pd.concat(abl).to_csv(out / "detinf_ablation.csv", index=False)
    F = pd.concat(floor)
    F.to_csv(out / "detinf_floor.csv", index=False)
    T = pd.concat(stored)
    T = T.assign(abs_diff=(T.p_mut - T.p_stored).abs())
    T.to_csv(out / "detinf_vs_stored.csv", index=False)
    write_json(out / "detinf_summary.json", dict(
        floor_max=float(F.abs_diff.max()), floor_p95=float(F.abs_diff.quantile(0.95)), floor_n=len(F), vs_stored_median=float(T.abs_diff.median()),
        vs_stored_p95=float(T.abs_diff.quantile(0.95)), vs_stored_max=float(T.abs_diff.max()), conditions=len(C),
        scope=scope))
    if F.abs_diff.max() > D["floor_tolerance"]:
        raise FatalError(f"repeated pass not reproducible: max |diff| {F.abs_diff.max():.3e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--variant", default=None)
    ap.add_argument("--scope", choices=["eligible", "independent"], default=None)
    a = ap.parse_args()
    from .lock import verify
    verify(require=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "DONE").exists():
        return
    try:
        run(a.models, out, a.variant, a.scope)
        write_json(out / "metrics.json", dict(finished=now(), what="detinf", variant=a.variant, scope=a.scope))
        (out / "DONE").write_text(now() + "\n")
    except FatalError as e:
        print(e, flush=True)
        sys.exit(EXIT_FATAL)
    except Exception:
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
