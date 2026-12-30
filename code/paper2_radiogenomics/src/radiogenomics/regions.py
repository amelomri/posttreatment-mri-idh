"""Region masks, region descriptors and mask morphology (Method 4.2-4.3, 4.5).

Unified labels: 1 NETC, 2 SNFH, 3 ET, 4 RC. Regions: ET, NETC, SNFH, RC, the peritumoural ring (a shell of ring_mm
around the whole lesion, inside the brain) and the whole lesion (all labels, incl. RC).
"""
import numpy as np
from scipy import ndimage

REGIONS = ["ET", "NETC", "SNFH", "RC", "ring", "whole"]
LABEL = {"NETC": 1, "SNFH": 2, "ET": 3, "RC": 4}
N_DESC = 4  # per region: log volume, log surface, sphericity, fraction of the whole lesion


def region_masks(seg, brain=None, ring_mm=5.0, spacing=(1.0, 1.0, 1.0)):
    m = {r: seg == v for r, v in LABEL.items()}
    whole = seg > 0
    m["whole"] = whole
    if whole.any():
        d = ndimage.distance_transform_edt(~whole, sampling=spacing)
        ring = (d > 0) & (d <= ring_mm)
    else:
        ring = np.zeros_like(whole)
    m["ring"] = ring & (brain > 0) if brain is not None else ring
    return {r: m[r] for r in REGIONS}


def surface_area(mask, spacing=(1.0, 1.0, 1.0)):
    """area (mm2) of the exposed voxel faces"""
    m = np.pad(mask.astype(np.int8), 1)
    sx, sy, sz = spacing
    face = {0: sy * sz, 1: sx * sz, 2: sx * sy}
    return float(sum(np.abs(np.diff(m, axis=a)).sum() * face[a] for a in range(3)))


def descriptors(masks, spacing=(1.0, 1.0, 1.0)):
    """(len(REGIONS), N_DESC) array; zeros for an empty region"""
    vox = float(np.prod(spacing))
    whole_v = masks["whole"].sum() * vox
    out = np.zeros((len(REGIONS), N_DESC), np.float32)
    for i, r in enumerate(REGIONS):
        v = masks[r].sum() * vox
        if v == 0:
            continue
        a = surface_area(masks[r], spacing)
        sph = (np.pi ** (1 / 3)) * (6 * v) ** (2 / 3) / a if a > 0 else 0.0
        out[i] = [np.log1p(v / 1000.0), np.log1p(a / 100.0), sph, v / whole_v if whole_v > 0 else 0.0]
    return out


def volumetric_features(masks, spacing=(1.0, 1.0, 1.0)):
    """flat dictionary for baseline B1: volumes (ml), surfaces (cm2), sphericity and volume ratios"""
    vox = float(np.prod(spacing)) / 1000.0
    vol = {r: masks[r].sum() * vox for r in REGIONS}
    f = {}
    d = descriptors(masks, spacing)
    for i, r in enumerate(REGIONS):
        f[f"{r}_volume_ml"] = vol[r]
        f[f"{r}_log_volume"] = d[i, 0]
        f[f"{r}_log_surface"] = d[i, 1]
        f[f"{r}_sphericity"] = d[i, 2]
        f[f"{r}_present"] = float(masks[r].sum() >= 11)
    tc = vol["ET"] + vol["NETC"]
    ratio = lambda a, b: a / b if b > 0 else 0.0  # noqa: E731
    f.update({"ET_over_TC": ratio(vol["ET"], tc), "NETC_over_TC": ratio(vol["NETC"], tc),
              "TC_over_whole": ratio(tc, vol["whole"]), "SNFH_over_whole": ratio(vol["SNFH"], vol["whole"]),
              "RC_over_whole": ratio(vol["RC"], vol["whole"]), "ET_over_whole": ratio(vol["ET"], vol["whole"])})
    return f


def morph_labels(seg, rng, max_voxels=2):
    """random dilation or erosion of every label by 1..max_voxels voxels (segmentation-robust training).
    Dilation grows each label into background only, in the order RC, SNFH, NETC, ET (ET last, so it wins);
    erosion turns the removed border voxels of each label into background."""
    it = int(rng.integers(1, max_voxels + 1))
    st = ndimage.generate_binary_structure(3, 1)
    out = seg.copy()
    if rng.random() < 0.5:
        for v in (4, 2, 1, 3):
            grown = ndimage.binary_dilation(seg == v, st, iterations=it)
            out[grown & (out == 0)] = v
    else:
        for v in (1, 2, 3, 4):
            m = seg == v
            out[m & ~ndimage.binary_erosion(m, st, iterations=it)] = 0
    return out
