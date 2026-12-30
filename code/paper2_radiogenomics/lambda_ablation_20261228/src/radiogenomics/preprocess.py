"""Preprocessing (Method 4.1): one cache file per scan, used by every model and by the radiomics baselines.

Per scan: the four sequences re-oriented to RAS, checked (or resampled) to 1 mm; the subtraction channel
clip(t1c - t1n, 0) on raw intensities (as for the segmentation models); per-channel z-score inside the brain mask;
the expert mask (labels re-mapped to 1 NETC, 2 SNFH, 3 ET, 4 RC) and the automatic masks M1 and M2:0..4. Everything
is cropped to the union of the lesions of all available masks plus margin_mm + cache_extra_mm, so that any later crop
(from any single mask) fits inside. Output: work/cache/<scan_id>.npz (uncompressed, float16 images, uint8 masks).

--expert-only (laptop, Gate 0): no automatic masks; the file is marked expert_only and is rebuilt by a later full run
(Lambda, after step 4). Radiomics features from it equal those of the full cache: same z-scoring (whole brain) and
regions; only the crop box differs, and it always holds the lesion plus the ring.

Run:  python -m radiogenomics.preprocess [--jobs 16] [--cohort UCSF-PDGM] [--expert-only]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage

from .io_utils import load_yaml, paths, read_nifti

SEQ = ["t1n", "t1c", "t2w", "t2f"]


def parse_label_map(s):
    """'1:1,2:2,4:3' -> {1: 1, 2: 2, 4: 3}; labels not listed become background"""
    if not isinstance(s, str) or not s.strip():
        return None
    return {int(a): int(b) for a, b in (kv.split(":") for kv in s.split(","))}


def remap(seg, mapping):
    out = np.zeros(seg.shape, np.uint8)
    for src, dst in mapping.items():
        out[seg == src] = dst
    return out


def to_spacing(arr, spacing, target, order):
    if np.allclose(spacing, target, atol=1e-3):
        return arr, False
    f = [s / t for s, t in zip(spacing, target)]
    return ndimage.zoom(arr, f, order=order), True


def is_expert_only(f):
    with np.load(f) as z:
        return bool(z["expert_only"]) if "expert_only" in z.files else False


def process(row, P, C, expert_only=False):
    target = C["target_spacing_mm"]
    out = Path(P["work"]["cache"]) / f"{row['scan_id']}.npz"
    if out.exists() and (expert_only or not is_expert_only(out)):
        return row["scan_id"], "exists"
    vols, notes = [], []
    affine = spacing = None
    for s in SEQ:
        a, affine, spacing = read_nifti(row[s])
        a, rs = to_spacing(a.astype(np.float32), spacing, target, 1)
        notes += [f"resampled {s} from {spacing}"] if rs else []
        vols.append(a)
    shape = vols[0].shape
    if any(v.shape != shape for v in vols):
        raise ValueError(f"{row['scan_id']}: sequences differ in shape {[v.shape for v in vols]}")
    vols.append(np.clip(vols[1] - vols[0], 0, None))  # subtraction on raw intensities
    if isinstance(row.get("brain_mask"), str) and row["brain_mask"]:
        brain = to_spacing(read_nifti(row["brain_mask"])[0] > 0, spacing, target, 0)[0]
    else:
        brain = np.any([v != 0 for v in vols[:4]], axis=0)
    img = np.zeros((5,) + shape, np.float16)
    for c, v in enumerate(vols):
        x = v[brain]
        mu, sd = float(x.mean()), float(x.std()) + 1e-6
        img[c] = np.where(brain, (v - mu) / sd, 0).astype(np.float16)

    masks = {}
    if isinstance(row.get("expert_mask"), str) and row["expert_mask"]:
        seg = read_nifti(row["expert_mask"])[0].astype(np.int16)
        seg = to_spacing(seg, spacing, target, 0)[0]
        masks["expert"] = remap(seg, parse_label_map(row["label_map"]))
    mdir = Path(P["work"]["masks"]) / row["scan_id"]
    auto = [("M1", "M1_ens.nii.gz")] + [(f"M2_{k}", f"M2_f{k}.nii.gz") for k in range(5)]
    missing = [fn for _, fn in auto if not (mdir / fn).exists()]
    if expert_only:
        auto, missing = [], []
        if "expert" not in masks:
            raise ValueError("no expert mask (--expert-only)")
    if missing:  # a cache file is never rebuilt, so it must not be written before step 4 has finished this scan
        raise ValueError(f"automatic masks missing ({', '.join(missing)}): run step 4 (nnunet_masks) for this scan "
                         f"first, see work/masks/masks_failed.csv")
    for name, fn in auto:
        if (mdir / fn).exists():
            seg = read_nifti(mdir / fn)[0].astype(np.uint8)
            masks[name] = to_spacing(seg, spacing, target, 0)[0]
    ov = Path(P["work"]["manifest"]).with_name("brats_overlap.csv")
    if ov.exists():  # out-of-fold automatic mask (brats_overlap.py): the fold model that never saw this scan
        o = pd.read_csv(ov).set_index("scan_id")
        if row["scan_id"] in o.index:
            src = o.loc[row["scan_id"], "oof_mask"]
            key = "M1" if src == "M1" else f"M2_{src.split(':')[1]}"
            if key in masks:
                masks["OOF"] = masks[key]
    for k, m in masks.items():
        if m.shape != shape:
            raise ValueError(f"{row['scan_id']}: mask {k} shape {m.shape} != image {shape}")

    union = np.any([m > 0 for m in masks.values()], axis=0) if masks else np.zeros(shape, bool)
    if not union.any():
        notes.append("no lesion in any mask: brain box used")
        union = brain
    margin = int(np.ceil(C["crop"]["margin_mm"] + C["crop"]["cache_extra_mm"]))
    idx = np.where(union)
    lo = [max(0, int(i.min()) - margin) for i in idx]
    hi = [min(n, int(i.max()) + 1 + margin) for i, n in zip(idx, shape)]
    sl = tuple(slice(a, b) for a, b in zip(lo, hi))
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, image=img[(slice(None),) + sl], brain=brain[sl].astype(np.uint8),
             **{f"mask_{k}": v[sl].astype(np.uint8) for k, v in masks.items()},
             box=np.array([lo, hi]), full_shape=np.array(shape), spacing=np.array(target, np.float32),
             affine=affine, notes=np.array("; ".join(notes)), expert_only=np.array(expert_only))
    return row["scan_id"], "; ".join(notes) or "ok"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--cohort", action="append")
    ap.add_argument("--expert-only", action="store_true", help="laptop / Gate 0: expert masks only, no nnU-Net masks")
    a = ap.parse_args()
    P, C = paths(), load_yaml("preprocessing.yaml")
    man = pd.read_csv(P["work"]["manifest"])
    if a.cohort:
        man = man[man.cohort.isin(a.cohort)]
    rows = [r.to_dict() for _, r in man.iterrows()]
    log = []
    with ProcessPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(process, r, P, C, a.expert_only): r["scan_id"] for r in rows}
        for f in as_completed(futs):
            try:
                log.append(f.result())
            except Exception as e:  # keep going; failures are listed at the end
                log.append((futs[f], f"FAILED: {e}"))
            print(*log[-1], flush=True)
    pd.DataFrame(log, columns=["scan_id", "status"]).to_csv(Path(P["work"]["cache"]) / "preprocess_log.csv", index=False)
    print("failed:", sum("FAILED" in s for _, s in log))


if __name__ == "__main__":
    main()
