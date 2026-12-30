"""RQ3 mask conditions of one examination (protocol v6, section 7; PREREGISTRATION.md "Final stage"). Pure numpy: used
by g12/post.py on Lambda (deep models) and by mac/stage6_mac.py on the Mac (radiomics models), so both use the same
masks. Error definitions (PREREGISTRATION.md "Final stage (stage 6)" B2, correction of 2026-12-02):
  missed small ET  an expert ET component of 11-200 voxels (26-connectivity) that no automatic ET component of
                   >= 11 voxels overlaps (E6, radiogenomics/error_analysis.py, unchanged)
  false ET         component level, as in Paper 1: an automatic ET component (26-connectivity) of > 10 voxels with no
                   voxel overlapping the expert ET, in every examination (also when the expert mask has ET)
Conditions (labels 1 NETC, 2 SNFH, 3 ET, 4 RC; the MRI, crop rule, preprocessing and classifier never change):
  expert           the expert mask (reference)
  auto             the Stage 4 automatic mask of the eligible fold model (combined effect of all errors)
  restoreET_<i>    auto with ONE missed small ET component i restored from the expert mask (its voxels set to ET)
  relabelET_<j>    auto with ONE false ET component j relabelled to the expert label of its voxels
Single corrections start from the automatic mask; every other voxel is unchanged."""
import numpy as np
from scipy import ndimage

ST26 = np.ones((3, 3, 3), bool)


def _components(m):
    lab, n = ndimage.label(m, ST26)
    sizes = ndimage.sum(m, lab, range(1, n + 1)) if n else []
    return lab, {i + 1: int(s) for i, s in enumerate(sizes)}


def _dice(a, b):
    s = a.sum() + b.sum()
    return 1.0 if s == 0 else 2.0 * float((a & b).sum()) / float(s)


def conditions(expert, auto, small=(11, 200), min_auto=11):
    """expert, auto: integer arrays (unified labels, same grid). Returns ({name: uint8 array}, summary dict)."""
    if expert.shape != auto.shape:
        raise ValueError(f"expert {expert.shape} and automatic {auto.shape} masks differ in shape")
    e = expert.astype(np.uint8)
    a = auto.astype(np.uint8)
    e_lab, e_sz = _components(e == 3)
    a_lab, a_sz = _components(a == 3)
    a_big = [j for j, s in a_sz.items() if s >= min_auto]
    a_big_mask = np.isin(a_lab, a_big)
    small_ids = [i for i, s in e_sz.items() if small[0] <= s <= small[1]]
    missed = [i for i in small_ids if not (a_big_mask & (e_lab == i)).any()]
    e_et = e == 3
    false_ids = [j for j in a_big if not (e_et & (a_lab == j)).any()]
    out = {"expert": e, "auto": a}
    for i in missed:
        c = a.copy()
        c[e_lab == i] = 3
        out[f"restoreET_{i}"] = c
    for j in false_ids:
        c = a.copy()
        v = a_lab == j
        c[v] = e[v]
        out[f"relabelET_{j}"] = c
    summ = dict(n_small_ET=len(small_ids), n_missed_small_ET=len(missed), missed_small_ET=int(bool(missed)),
                false_ET=int(bool(false_ids)), n_false_ET_components=len(false_ids),
                missed_voxels=";".join(str(e_sz[i]) for i in missed),
                false_voxels=";".join(str(a_sz[j]) for j in false_ids),
                dice_whole=_dice(e > 0, a > 0), dice_ET=_dice(e == 3, a == 3))
    return out, summ
