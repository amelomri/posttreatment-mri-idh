"""Hand-crafted features for the radiomics baselines (Experiments, B1 and B2), from the preprocessed cache.

B1  volumetric descriptors per region (volume, surface, sphericity, presence) and volume ratios (regions.py)
B2  PyRadiomics (configs/radiomics_params.yaml): shape features once per region, first-order and texture features per
    region and channel (t1n, t1c, t2w, t2f, sub). Absent regions (< 11 voxels) give missing values.
Regions: ET, NETC, SNFH, RC, ring, whole. Mask source: expert by default; OOF (the clean out-of-fold nnU-Net mask,
brats_overlap.py), M1, M2:k for the robustness analysis.
Output: work/features/<kind>_<mask>.csv, one row per scan (scan_id + features), and <kind>_<mask>.json (mask, scan
counts, failures, code version, table checksum; PyRadiomics version and parameter file).

Run (DGX):  python -m radiogenomics.features --kind volumetric --mask expert
            python -m radiogenomics.features --kind pyradiomics --mask expert --jobs 32
"""
import argparse
import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

import datetime

from .io_utils import code_hash, config_path, load_yaml, paths, sha256, write_json
from .regions import REGIONS, region_masks, volumetric_features

CHANNELS = ["t1n", "t1c", "t2w", "t2f", "sub"]


def _load(cache, scan_id, mask):
    with np.load(f"{cache}/{scan_id}.npz") as z:
        key = {"expert": "mask_expert", "M1": "mask_M1", "OOF": "mask_OOF"}.get(mask) or f"mask_M2_{mask.split(':')[1]}"
        if key not in z.files:
            return None
        return z["image"].astype(np.float32), z[key], z["brain"] > 0, tuple(float(s) for s in z["spacing"])


def volumetric(scan_id, cache, prep, mask):
    d = _load(cache, scan_id, mask)
    if d is None:
        return scan_id, None
    _, seg, brain, sp = d
    return scan_id, volumetric_features(region_masks(seg, brain, prep["ring_mm"], sp), sp)


def pyradiomics(scan_id, cache, prep, mask, params):
    import SimpleITK as sitk
    from radiomics import featureextractor
    logging.getLogger("radiomics").setLevel(logging.ERROR)
    d = _load(cache, scan_id, mask)
    if d is None:
        return scan_id, None
    img, seg, brain, sp = d
    masks = region_masks(seg, brain, prep["ring_mm"], sp)
    ext = featureextractor.RadiomicsFeatureExtractor(params)        # intensity and texture, per channel
    ext.enableFeatureClassByName("shape", enabled=False)
    shape_ext = featureextractor.RadiomicsFeatureExtractor(params)  # shape, once per region
    shape_ext.disableAllFeatures()
    shape_ext.enableFeatureClassByName("shape")

    def to_sitk(a, is_mask=False):
        im = sitk.GetImageFromArray(np.transpose(a.astype(np.uint8 if is_mask else np.float32), (2, 1, 0)))
        im.SetSpacing(sp)
        return im

    f = {}
    for r in REGIONS:
        m = masks[r]
        if m.sum() < prep["absent_min_voxels"]:
            continue
        ms = to_sitk(m, True)
        for k, v in shape_ext.execute(to_sitk(img[0]), ms).items():
            if not k.startswith("diagnostics"):
                f[f"{r}__{k.replace('original_', '')}"] = float(v)
        for c, ch in enumerate(CHANNELS):
            for k, v in ext.execute(to_sitk(img[c]), ms).items():
                if not k.startswith("diagnostics"):
                    f[f"{r}__{ch}__{k.replace('original_', '')}"] = float(v)
    return scan_id, f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", required=True, choices=["volumetric", "pyradiomics"])
    ap.add_argument("--mask", default="expert")
    ap.add_argument("--jobs", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    P, prep = paths(), load_yaml("preprocessing.yaml")
    params = str(config_path("radiomics_params.yaml"))
    man = pd.read_csv(P["work"]["manifest"])
    ids = man.scan_id.tolist()[: a.limit or None]
    out = Path(P["work"]["features"]) / f"{a.kind}_{a.mask.replace(':', '')}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, failed = [], []
    with ProcessPoolExecutor(a.jobs) as ex:
        if a.kind == "volumetric":
            futs = {ex.submit(volumetric, s, P["work"]["cache"], prep, a.mask): s for s in ids}
        else:
            futs = {ex.submit(pyradiomics, s, P["work"]["cache"], prep, a.mask, params): s for s in ids}
        for i, fu in enumerate(as_completed(futs)):
            try:
                sid, f = fu.result()
                if f is not None:
                    rows.append(dict(scan_id=sid, **f))
            except Exception as e:  # listed at the end
                failed.append((futs[fu], str(e)))
            if (i + 1) % 50 == 0:
                print(f"{i + 1}/{len(ids)}", flush=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    meta = dict(kind=a.kind, mask=a.mask, n_scans=len(rows), n_failed=len(failed), failed=failed,
                created=datetime.datetime.now().isoformat(timespec="seconds"), code_hash=code_hash(),
                table_sha256=sha256(out), preprocessing=prep)
    if a.kind == "pyradiomics":   # the configuration and version that produced the table (reusable in later papers)
        import radiomics
        meta.update(pyradiomics_version=radiomics.__version__, params_file=Path(params).read_text(),
                    params_sha256=sha256(params))
    write_json(meta, out.with_suffix(".json"))
    print("wrote", out, len(rows), "scans;", len(failed), "failed", failed[:5], "| metadata", out.with_suffix(".json"))


if __name__ == "__main__":
    main()
