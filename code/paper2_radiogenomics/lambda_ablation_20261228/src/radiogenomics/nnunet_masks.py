"""Automatic masks from the five nnU-Net fold models (Method 4.2).

For every scan of the manifest:
  M2:k  the segmentation of fold model k alone (k = 0..4), saved as masks/<scan_id>/M2_f<k>.nii.gz
  M1    the ensemble: mean of the five softmax outputs, arg-max, saved as masks/<scan_id>/M1_ens.nii.gz
  probs.npz  the class probabilities of each fold model (uint8, cropped to the lesion region; load_probs())
One pass per scan: the case is preprocessed once and each fold's softmax is computed once.

Inputs are the five channels the models were trained on (dataset.json): t1n, t1c, t2w, t2f and the subtraction
clip(t1c - t1n, 0) on raw intensities; they are written to work/nnunet_inputs/<scan_id>_000{0..4}.nii.gz
(links for the four sequences). The network is the standard nnU-Net PlainConvUNet built from plans.json, so no custom
trainer class is needed. Labels of the output: 1 NETC, 2 SNFH, 3 ET, 4 RC. No post-processing is applied.

Run (DGX):  python -m radiogenomics.nnunet_masks [--cohort UCSF-ALPTDG] [--limit 5] [--no-tta]
"""
import argparse
import inspect
import os
import time
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd
import torch

from .io_utils import data_file, paths, read_json

SEQ = ["t1n", "t1c", "t2w", "t2f"]


def same_geometry(imgs, tol=1e-3):
    a = imgs[0]
    return all(i.shape == a.shape and np.allclose(i.affine, a.affine, atol=tol) for i in imgs[1:])


def write_inputs(row, out_dir):
    """links to the four sequences + the subtraction channel, in the nnU-Net channel order. If the four files do not
    share one voxel grid (e.g. one stored in another orientation; nnU-Net would only warn and stack misaligned
    arrays), all channels are re-oriented to RAS and written as copies; if they still differ, the scan fails."""
    out_dir.mkdir(parents=True, exist_ok=True)
    imgs = [nib.load(data_file(row[s])) for s in SEQ]
    if not same_geometry(imgs):
        imgs = [nib.as_closest_canonical(i) for i in imgs]
        if not same_geometry(imgs):
            raise ValueError(f"{row.scan_id}: the four sequences are not on one voxel grid even after re-orientation "
                             f"to RAS: {[i.shape for i in imgs]}; register them first")
        files = []
        for ch, i in enumerate(imgs):
            dst = out_dir / f"{row.scan_id}_{ch:04d}.nii.gz"
            if dst.is_symlink() or dst.exists():
                dst.unlink()  # never write through an old link: it points to the original data file
            nib.save(nib.Nifti1Image(np.asanyarray(i.dataobj), i.affine, i.header), str(dst))
            files.append(str(dst))
        a, b = (np.asanyarray(imgs[k].dataobj).astype(np.float32) for k in (0, 1))
        sub = out_dir / f"{row.scan_id}_0004.nii.gz"
        nib.save(nib.Nifti1Image(np.clip(b - a, 0, None), imgs[0].affine, imgs[0].header), str(sub))
        print(f"   {row.scan_id}: sequences in different orientations, inputs re-oriented to RAS", flush=True)
        return files + [str(sub)]
    files = []
    for ch, s in enumerate(SEQ):
        dst = out_dir / f"{row.scan_id}_{ch:04d}.nii.gz"
        if not dst.exists():
            src = Path(data_file(row[s])).resolve()
            if src.name.endswith(".nii.gz"):
                dst.symlink_to(src)
            else:  # .nii or other: re-save as .nii.gz so that nnU-Net's reader accepts the file ending
                nib.save(nib.load(str(src)), str(dst))
        files.append(str(dst))
    sub = out_dir / f"{row.scan_id}_0004.nii.gz"
    if not sub.exists():
        a, b = nib.load(data_file(row["t1n"])), nib.load(data_file(row["t1c"]))
        da, db = np.asanyarray(a.dataobj).astype(np.float32), np.asanyarray(b.dataobj).astype(np.float32)
        if da.shape != db.shape:
            raise ValueError(f"{row.scan_id}: t1n/t1c shape mismatch {da.shape} vs {db.shape}")
        nib.save(nib.Nifti1Image(np.clip(db - da, 0, None), a.affine, a.header), str(sub))
    files.append(str(sub))
    return files


def build_predictor(cfg, tta):
    from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    from nnunetv2.training.nnUNetTrainer.nnUNetTrainer import nnUNetTrainer
    from nnunetv2.utilities.label_handling.label_handling import determine_num_input_channels
    from nnunetv2.utilities.plans_handling.plans_handler import PlansManager

    folder = Path(cfg["model_folder"])
    dataset_json = read_json(folder / "dataset.json")
    pm = PlansManager(read_json(folder / "plans.json"))
    cm = pm.get_configuration(cfg["configuration"])
    lm = pm.get_label_manager(dataset_json)
    n_in = determine_num_input_channels(pm, cm, dataset_json)
    # nnU-Net 2.8 takes (plans_manager, configuration_manager, ...); older versions took the architecture class name
    # and kwargs. Same check as nnU-Net's own nnUNetPredictor.initialize_from_trained_model_folder.
    if "plans_manager" in inspect.signature(nnUNetTrainer.build_network_architecture).parameters:
        net = nnUNetTrainer.build_network_architecture(pm, cm, n_in, lm.num_segmentation_heads,
                                                       enable_deep_supervision=False)
    else:
        net = nnUNetTrainer.build_network_architecture(cm.network_arch_class_name, cm.network_arch_init_kwargs,
                                                       cm.network_arch_init_kwargs_req_import, n_in,
                                                       lm.num_segmentation_heads, enable_deep_supervision=False)
    params, mirror = [], None
    for k in cfg["folds"]:
        ck = torch.load(folder / f"fold_{k}" / cfg["checkpoint"], map_location="cpu", weights_only=False)
        sd = {key.replace("_orig_mod.", "").replace("module.", ""): v for key, v in ck["network_weights"].items()}
        params.append(sd)
        mirror = ck.get("inference_allowed_mirroring_axes", mirror)
    device = torch.device(cfg.get("device", "cuda"))
    pred = nnUNetPredictor(tile_step_size=0.5, use_gaussian=True, use_mirroring=tta, perform_everything_on_device=True,
                           device=device, verbose=False, verbose_preprocessing=False, allow_tqdm=False)
    pred.manual_initialization(net, pm, cm, params, dataset_json, "nnUNetTrainer", mirror)
    return pred, pm, cm, lm, dataset_json, params


PROB_MARGIN = 10   # voxels around the union of the fold segmentations kept in probs.npz


def predict_case(pred, pm, cm, lm, dataset_json, params, files, out_dir):
    """M2_f<k>.nii.gz, M1_ens.nii.gz and probs.npz: the class probabilities of every fold model (classes 1-4, uint8 =
    round(255 p), background = 255 - sum), cropped to the union of the fold segmentations + PROB_MARGIN voxels, in the
    voxel order of the NIfTI masks (nibabel's array of M2_f<k>.nii.gz, not re-oriented). M1, other ensembles, other
    ET rules and probability thresholds can be rebuilt from it without the GPU (Paper 1 did not keep them)."""
    from nnunetv2.inference.export_prediction import convert_predicted_logits_to_segmentation_with_correct_shape

    data, _, props = cm.preprocessor_class(verbose=False).run_case(files, None, pm, cm, dataset_json)
    data = torch.from_numpy(data).to(dtype=torch.float32)
    rw = pm.image_reader_writer_class()
    mean_prob, probs, fg = None, [], None
    for k, sd in zip(range(len(params)), params):
        pred.network.load_state_dict(sd)
        logits = pred.predict_sliding_window_return_logits(data).to("cpu", dtype=torch.float32)
        seg, prob = convert_predicted_logits_to_segmentation_with_correct_shape(logits, pm, cm, lm, props,
                                                                                return_probabilities=True)
        rw.write_seg(seg, str(out_dir / f"M2_f{k}.nii.gz"), props)
        # SimpleITK reader: arrays are (z, y, x) of the image; the NIfTI voxel order (i, j, k) is the reverse
        probs.append(np.round(np.asarray(prob[1:], np.float32).transpose(0, 3, 2, 1) * 255).astype(np.uint8))
        f = np.asarray(seg).transpose(2, 1, 0) > 0
        fg = f if fg is None else fg | f
        p = torch.softmax(logits, 0)
        mean_prob = p if mean_prob is None else mean_prob + p
    mean_prob /= len(params)
    seg = convert_predicted_logits_to_segmentation_with_correct_shape(torch.log(mean_prob + 1e-8), pm, cm, lm, props)
    rw.write_seg(seg, str(out_dir / "M1_ens.nii.gz"), props)
    shape = probs[0].shape[1:]
    if fg.any():
        idx = np.where(fg)
        lo = [max(0, int(i.min()) - PROB_MARGIN) for i in idx]
        hi = [min(n, int(i.max()) + 1 + PROB_MARGIN) for i, n in zip(idx, shape)]
    else:  # no lesion in any fold: an empty crop
        lo, hi = [0, 0, 0], [0, 0, 0]
    sl = (slice(None),) + tuple(slice(a, b) for a, b in zip(lo, hi))
    np.savez_compressed(out_dir / "probs.npz", prob=np.stack([p[sl] for p in probs]), box=np.array([lo, hi]),
                        shape=np.array(shape), classes=np.array(["NETC", "SNFH", "ET", "RC"]), scale=255,
                        axis_order=np.array("NIfTI voxel order of M2_f<k>.nii.gz (nibabel, not re-oriented)"))


def load_probs(path):
    """probs.npz -> float32 array (folds, 5 classes incl. background, *full shape) in the voxel order of the masks"""
    with np.load(path) as z:
        lo, hi = z["box"]
        n_f = z["prob"].shape[0]
        out = np.zeros((n_f, 5) + tuple(z["shape"]), np.float32)
        out[:, 0] = 1.0
        if (hi > lo).all():
            sl = tuple(slice(a, b) for a, b in zip(lo, hi))
            p = z["prob"].astype(np.float32) / float(z["scale"])
            for k in range(n_f):
                out[(k, slice(1, 5)) + sl] = p[k]
                out[(k, 0) + sl] = np.clip(1 - p[k].sum(0), 0, 1)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cohort", action="append", help="restrict to these cohorts (repeatable)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N scans (timing test)")
    ap.add_argument("--no-tta", action="store_true", help="no mirroring test-time augmentation")
    a = ap.parse_args()
    P = paths()
    cfg = P["nnunet"]
    man = pd.read_csv(P["work"]["manifest"])
    if a.cohort:
        man = man[man.cohort.isin(a.cohort)]
    if a.limit:
        man = man.head(a.limit)
    tta = cfg.get("mirroring_tta", True) and not a.no_tta
    pred, pm, cm, lm, dj, params = build_predictor(cfg, tta)
    n_folds = len(params)
    done, failed = 0, []
    t0 = time.time()
    for _, row in man.iterrows():
        out_dir = Path(P["work"]["masks"]) / row.scan_id
        if (out_dir / "M1_ens.nii.gz").exists() and (out_dir / "probs.npz").exists() and \
                all((out_dir / f"M2_f{k}.nii.gz").exists() for k in range(n_folds)):
            continue
        try:  # one bad scan must not stop a long GPU run: it is listed at the end and in masks_failed.csv
            files = write_inputs(row, Path(P["work"]["nnunet_inputs"]))
            out_dir.mkdir(parents=True, exist_ok=True)
            predict_case(pred, pm, cm, lm, dj, params, files, out_dir)
        except Exception as e:
            failed.append((row.scan_id, f"{type(e).__name__}: {e}"))
            print(f"FAILED {row.scan_id}: {failed[-1][1]}", flush=True)
            continue
        done += 1
        print(f"[{done}] {row.scan_id}  {(time.time() - t0) / done:.1f} s/scan", flush=True)
    log = Path(P["work"]["masks"]) / "masks_failed.csv"
    log.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(failed, columns=["scan_id", "error"]).to_csv(log, index=False)
    print(f"finished: {done} new scans, {len(failed)} failed (listed in {log}); masks in {P['work']['masks']}")


if __name__ == "__main__":
    os.environ.setdefault("nnUNet_raw", "/tmp/nnunet_unused")  # nnU-Net warns if these are unset; not used here
    os.environ.setdefault("nnUNet_preprocessed", "/tmp/nnunet_unused")
    os.environ.setdefault("nnUNet_results", "/tmp/nnunet_unused")
    main()
