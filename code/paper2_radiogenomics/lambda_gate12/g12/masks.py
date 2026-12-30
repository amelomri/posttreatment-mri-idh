"""Phase 1 (a): automatic masks for the segmentation-eligible development patients, both examinations, each from a
fold model that never saw any examination of the patient (inputs.mask_source: first clean fold; the five-fold
ensemble M1 if no fold saw the patient). One job per mask source (M2:0 .. M2:4, M1). No mirroring TTA (as
configs/paths.yaml). Output: masks/<scan_id>/auto.nii.gz (labels 1 NETC, 2 SNFH, 3 ET, 4 RC) and qc.csv per source.

QC per mask: labels within {0..4}, lesion not empty (>= masks.min_lesion_voxels), volume per class (ml), Dice of the
whole lesion with the expert mask (descriptive). QC flags are reported, not fatal.

  python -m g12.masks --source M2:3 --out <run>/masks
"""
import argparse
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

from .common import EXIT_FATAL, EXIT_OOM, FatalError, cfg, env_path, log, now, rh, write_json
from . import inputs


def assignments():
    """DataFrame scan_id, patient_id, source for every eligible development examination"""
    E = inputs.eligibility()
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    S = inputs.scans()
    E = E.assign(source=E.folds_seen.map(inputs.mask_source))
    if E.source.isna().any():
        raise FatalError("an eligible patient has no clean fold model")
    return S.merge(E[["patient_id", "source"]], on="patient_id")


def build(source):
    from radiogenomics.nnunet_masks import build_predictor
    import torch
    folds = list(range(5)) if source == "M1" else [int(source.split(":")[1])]
    dev = os.environ.get("G12_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
    c = dict(model_folder=str(env_path("G12_NNUNET")), configuration="3d_fullres", folds=folds,
             checkpoint="checkpoint_final.pth", device=dev)
    pred, pm, cm, lm, dj, params = build_predictor(c, tta=False)
    pred.perform_everything_on_device = dev == "cuda"
    pred.tile_step_size = rh("G12_TILE_STEP", 0.5)     # nnU-Net default 0.5; rehearsal (CPU) only: larger step
    return pred, pm, cm, lm, dj, params


def predict(model, files, out_file):
    import torch
    from nnunetv2.inference.export_prediction import convert_predicted_logits_to_segmentation_with_correct_shape
    pred, pm, cm, lm, dj, params = model
    data, _, props = cm.preprocessor_class(verbose=False).run_case(files, None, pm, cm, dj)
    data = torch.from_numpy(data).to(dtype=torch.float32)
    mean = None
    for sd in params:
        pred.network.load_state_dict(sd)
        p = torch.softmax(pred.predict_sliding_window_return_logits(data).to("cpu", dtype=torch.float32), 0)
        mean = p if mean is None else mean + p
    mean /= len(params)
    seg = convert_predicted_logits_to_segmentation_with_correct_shape(torch.log(mean + 1e-8), pm, cm, lm, props)
    tmp = str(out_file).replace(".nii.gz", ".tmp.nii.gz")
    pm.image_reader_writer_class().write_seg(seg, tmp, props)
    os.replace(tmp, out_file)


def qc(scan, out_file, expert_file):
    import nibabel as nib
    m = nib.load(str(out_file))
    a = np.asanyarray(m.dataobj).astype(np.int16)
    vox = float(np.prod(m.header.get_zooms()[:3])) / 1000.0
    r = dict(scan_id=scan, labels=",".join(map(str, np.unique(a))), labels_ok=bool(set(np.unique(a)) <= {0, 1, 2, 3, 4}),
             lesion_voxels=int((a > 0).sum()))
    for k, n in ((1, "NETC"), (2, "SNFH"), (3, "ET"), (4, "RC")):
        r[f"{n}_ml"] = round(float((a == k).sum()) * vox, 2)
    r["not_empty"] = r["lesion_voxels"] >= cfg()["masks"]["min_lesion_voxels"]
    try:
        e = np.asanyarray(nib.load(str(expert_file)).dataobj) > 0
        if e.shape == a.shape:
            inter = float((e & (a > 0)).sum())
            r["dice_whole_vs_expert"] = round(2 * inter / max(1.0, float(e.sum() + (a > 0).sum())), 3)
    except Exception as ex:      # descriptive only
        r["dice_whole_vs_expert"] = f"n/a ({type(ex).__name__})"
    r["qc_pass"] = r["labels_ok"] and r["not_empty"]
    return r


def run(source, out):
    from radiogenomics.nnunet_masks import write_inputs
    A = assignments()
    A = A[A.source == source]
    data = env_path("G12_DATA")
    out = Path(out)
    rows, t0 = [], time.time()
    log(f"masks {source}: {len(A)} examinations")
    if A.empty:
        return
    model = build(source)
    for i, r in enumerate(A.itertuples(), 1):
        d = out / r.scan_id
        f = d / "auto.nii.gz"
        exp = data / r.expert_mask
        if not f.exists():
            row = pd.Series({k: str(data / getattr(r, k)) for k in ("t1n", "t1c", "t2w", "t2f")} | {"scan_id": r.scan_id})
            files = write_inputs(row, env_path("G12_RUN") / "nnunet_inputs")
            d.mkdir(parents=True, exist_ok=True)
            predict(model, files, f)
            write_json(d / "info.json", dict(scan_id=r.scan_id, patient_id=r.patient_id, source=source,
                                             tta=False, written=now()))
        rows.append(qc(r.scan_id, f, exp) | {"patient_id": r.patient_id, "source": source})
        log(f"masks {source}: {i}/{len(A)} {r.scan_id} ({(time.time() - t0) / i:.1f} s/examination)")
    pd.DataFrame(rows).to_csv(out / f"qc_{source.replace(':', '')}.csv", index=False)
    (out / f"DONE_{source.replace(':', '')}").write_text(now() + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.environ.setdefault("nnUNet_raw", "/tmp/nnunet_unused")
    os.environ.setdefault("nnUNet_preprocessed", "/tmp/nnunet_unused")
    os.environ.setdefault("nnUNet_results", "/tmp/nnunet_unused")
    try:
        run(a.source, a.out)
    except FatalError as e:
        print(e, flush=True)
        sys.exit(EXIT_FATAL)
    except Exception as e:
        traceback.print_exc()
        sys.exit(EXIT_OOM if "out of memory" in str(e).lower() else 1)


if __name__ == "__main__":
    main()
