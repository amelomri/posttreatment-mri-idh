"""Final stage: the five fold-model masks of EVERY development examination (input of the segmentation-robust
training only; a fold model may have seen the examination, which is allowed for training and never used for an
evaluation). One job per fold model (M2:0 .. M2:4). No mirroring TTA. Output: masks/<scan_id>/M2_f<k>.nii.gz (labels
1 NETC, 2 SNFH, 3 ET, 4 RC), qc_M2<k>.csv, DONE_M2<k>. Evaluations with automatic masks (RQ3) use the Stage 4 masks
of the eligible fold only (g12/rq3.py).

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

from .common import EXIT_FATAL, EXIT_OOM, FatalError, cfg, env_path, log, now, rehearsal, rh, write_json
from . import inputs


def assignments():
    """DataFrame of every development examination (scan_id, patient_id, image and mask paths)"""
    return inputs.scans()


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


def _fake(expert_file, label_map, out_file):
    """rehearsal only: the expert mask (unified labels) eroded by one voxel stands in for a fold-model mask"""
    import nibabel as nib
    from scipy import ndimage
    from radiogenomics.preprocess import parse_label_map, remap
    ex = nib.load(str(expert_file))
    e = remap(np.rint(np.asanyarray(ex.dataobj)).astype(np.int16), parse_label_map(label_map))
    e[(e > 0) & ~ndimage.binary_erosion(e > 0)] = 0
    img = nib.Nifti1Image(e.astype(np.uint8), ex.affine, ex.header)
    img.set_data_dtype(np.uint8)
    nib.save(img, str(out_file))


def run(source, out):
    from radiogenomics.nnunet_masks import write_inputs
    A = assignments()
    data = env_path("G12_DATA")
    out = Path(out)
    rows, t0 = [], time.time()
    log(f"masks {source}: {len(A)} examinations")
    if A.empty:
        return
    model = build(source)
    for i, r in enumerate(A.itertuples(), 1):
        d = out / r.scan_id
        f = d / f"M2_f{source.split(':')[1]}.nii.gz"
        exp = data / r.expert_mask
        if not f.exists():
            row = pd.Series({k: str(data / getattr(r, k)) for k in ("t1n", "t1c", "t2w", "t2f")} | {"scan_id": r.scan_id})
            d.mkdir(parents=True, exist_ok=True)
            if rehearsal() and os.environ.get("G12_FAKE_MASKS") and (source != "M2:0" or i > 1):
                _fake(exp, r.label_map, f)       # rehearsal only (CPU: ~6 min per nnU-Net examination)
            else:
                files = write_inputs(row, env_path("G12_RUN") / "nnunet_inputs")
                predict(model, files, f)
            write_json(d / f"info_{f.name[:-7]}.json", dict(scan_id=r.scan_id, patient_id=r.patient_id, source=source,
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
