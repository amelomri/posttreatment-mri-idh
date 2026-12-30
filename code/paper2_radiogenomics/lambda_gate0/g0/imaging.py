"""Image loading shared by the image checks, the duplicate check and the feature extraction (SimpleITK).

Every image and mask is re-oriented to LPS; masks are relabelled to the unified labels (1 NETC, 2 SNFH, 3 ET, 4 RC);
sequences and masks whose grid differs from the T1c grid are resampled onto it (logged in notes)."""
from pathlib import Path

import numpy as np
import SimpleITK as sitk

from .common import ALP, DATA, PDGM, cfg

RCFG = cfg("radiomics_gate0.yaml")
SEQ_COLS = {"t1n": "t1n", "t1c": "t1c", "t2w": "t2w", "t2f": "t2f"}


def orient_code(img):
    return sitk.DICOMOrientImageFilter.GetOrientationFromDirectionCosines(img.GetDirection())


def header(path):
    r = sitk.ImageFileReader()
    r.SetFileName(str(path))
    r.ReadImageInformation()
    return dict(size=tuple(r.GetSize()), spacing=tuple(round(s, 4) for s in r.GetSpacing()),
                origin=tuple(round(o, 3) for o in r.GetOrigin()), direction=tuple(round(d, 4) for d in r.GetDirection()),
                orientation=sitk.DICOMOrientImageFilter.GetOrientationFromDirectionCosines(r.GetDirection()))


def read(path, pixel=sitk.sitkFloat32):
    return sitk.DICOMOrient(sitk.ReadImage(str(path), pixel), RCFG["preprocessing"]["orientation"])


def same_grid(a, b, tol=1e-3):
    return (a.GetSize() == b.GetSize() and np.allclose(a.GetSpacing(), b.GetSpacing(), atol=tol)
            and np.allclose(a.GetOrigin(), b.GetOrigin(), atol=10 * tol)
            and np.allclose(a.GetDirection(), b.GetDirection(), atol=tol))


def onto(img, ref, nearest=False):
    return sitk.Resample(img, ref, sitk.Transform(), sitk.sitkNearestNeighbor if nearest else sitk.sitkBSpline,
                         0.0, img.GetPixelID())


def resample_iso(img, spacing, nearest=False):
    sp = np.array(img.GetSpacing())
    if np.allclose(sp, spacing, atol=1e-3):
        return img
    size = [int(round(n * s / t)) for n, s, t in zip(img.GetSize(), sp, spacing)]
    return sitk.Resample(img, size, sitk.Transform(), sitk.sitkNearestNeighbor if nearest else sitk.sitkBSpline,
                         img.GetOrigin(), tuple(spacing), img.GetDirection(), 0.0, img.GetPixelID())


def relabel(seg_img, cohort):
    lm = {int(k): int(v) for k, v in RCFG["preprocessing"]["label_maps"][cohort].items()}
    a = np.rint(sitk.GetArrayFromImage(seg_img)).astype(np.int16)
    vals = set(np.unique(a).tolist()) - {0}
    bad = vals - set(lm)
    if bad:
        raise ValueError(f"unexpected label values {sorted(bad)} for {cohort} (expected {sorted(lm)})")
    out = np.zeros(a.shape, np.uint8)
    for k, v in lm.items():
        out[a == k] = v
    im = sitk.GetImageFromArray(out)
    im.CopyInformation(seg_img)
    return im


def brain_mask(cohort, seqs, brain_path=None):
    """uint8 image on the reference grid"""
    ref = seqs["t1c"]
    if RCFG["preprocessing"]["brain_mask"][cohort] == "brain_segmentation" and brain_path and Path(brain_path).exists():
        b = read(brain_path, sitk.sitkUInt8)
        b = b if same_grid(b, ref) else onto(b, ref, nearest=True)
        arr = sitk.GetArrayFromImage(b) > 0
    else:
        arr = np.zeros(sitk.GetArrayFromImage(ref).shape, bool)
        for s in seqs.values():
            arr |= sitk.GetArrayFromImage(s) != 0
        im = sitk.GetImageFromArray(arr.astype(np.uint8))
        im.CopyInformation(ref)
        arr = sitk.GetArrayFromImage(sitk.BinaryFillhole(im)) > 0
    im = sitk.GetImageFromArray(arr.astype(np.uint8))
    im.CopyInformation(ref)
    return im


def load_scan(row, iso=True):
    """row: manifest row (paths relative to DATA). Returns dict(seqs={t1n,t1c,t2w,t2f: float images},
    seg=unified uint8, brain=uint8, notes=[...]) on one 1 mm grid, LPS."""
    notes = []
    seqs = {k: read(DATA / row[c]) for k, c in SEQ_COLS.items()}
    ref = seqs[RCFG["preprocessing"]["reference_sequence"]]
    for k in seqs:
        if not same_grid(seqs[k], ref):
            notes.append(f"{k} grid differs from t1c: resampled")
            seqs[k] = onto(seqs[k], ref)
    seg = read(DATA / row["expert_mask"], sitk.sitkFloat32)
    if not same_grid(seg, ref):
        notes.append("mask grid differs from t1c: resampled (nearest)")
        seg = onto(seg, ref, nearest=True)
    seg = relabel(seg, row["cohort"])
    bp = row.get("brain_mask")
    brain = brain_mask(row["cohort"], seqs, DATA / bp if isinstance(bp, str) and bp else None)
    if iso:
        sp = RCFG["preprocessing"]["resample_mm"]
        if not np.allclose(ref.GetSpacing(), sp, atol=1e-3):
            notes.append(f"spacing {tuple(round(s, 3) for s in ref.GetSpacing())} resampled to {tuple(sp)}")
        seqs = {k: resample_iso(v, sp) for k, v in seqs.items()}
        seg = resample_iso(seg, sp, nearest=True)
        brain = resample_iso(brain, sp, nearest=True)
    b = sitk.GetArrayFromImage(brain) > 0
    s = sitk.GetArrayFromImage(seg) > 0
    if (s & ~b).any():                      # lesion voxels outside the brain mask: add them to the brain
        notes.append(f"{int((s & ~b).sum())} lesion voxels outside the brain mask added to it")
        nb = sitk.GetImageFromArray((b | s).astype(np.uint8))
        nb.CopyInformation(brain)
        brain = nb
    return dict(seqs=seqs, seg=seg, brain=brain, notes=notes)


def arr(img):
    """numpy array in (x, y, z) order with the matching spacing (x, y, z)"""
    return np.transpose(sitk.GetArrayFromImage(img), (2, 1, 0)), tuple(img.GetSpacing())
