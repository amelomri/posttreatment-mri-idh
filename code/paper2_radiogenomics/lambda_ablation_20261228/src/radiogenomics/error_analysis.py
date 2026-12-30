"""Segmentation error types of the automatic masks against the expert masks (RQ3, E6), defined in this paper:

  false_ET         the expert mask has no ET, the automatic mask has an ET component of more than 10 voxels
  missed_small_ET  the expert mask has an ET lesion of 11-200 voxels that no automatic ET component of more than
                   10 voxels overlaps (26-connectivity)
  cavity_error     the expert or the automatic mask has RC (>= 11 voxels) and the RC Dice is below 0.5
plus whole-lesion and ET Dice. One row per scan and automatic mask (M1, M2:0..4).
Output: work/tables/segmentation_errors.csv

Run:  python -m radiogenomics.error_analysis
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage

from .io_utils import paths

ST26 = np.ones((3, 3, 3), bool)


def dice(a, b):
    s = a.sum() + b.sum()
    return 1.0 if s == 0 else 2.0 * (a & b).sum() / s


def components(m, min_size=1):
    lab, n = ndimage.label(m, ST26)
    if n == 0:
        return lab, []
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return lab, [i + 1 for i, s in enumerate(sizes) if s >= min_size]


def errors(expert, auto):
    e_et, a_et = expert == 3, auto == 3
    a_lab, a_big = components(a_et, 11)
    a_big_mask = np.isin(a_lab, a_big)
    e_lab, e_ids = components(e_et, 1)
    sizes = ndimage.sum(e_et, e_lab, e_ids) if e_ids else []
    small = [i for i, s in zip(e_ids, sizes) if 11 <= s <= 200]
    missed = sum(1 for i in small if not (a_big_mask & (e_lab == i)).any())
    e_rc, a_rc = expert == 4, auto == 4
    rc_present = e_rc.sum() >= 11 or a_rc.sum() >= 11
    return dict(false_ET=int(e_et.sum() == 0 and len(a_big) > 0), missed_small_ET=int(missed > 0),
                n_small_ET=len(small), n_missed_small_ET=missed,
                cavity_error=int(rc_present and dice(e_rc, a_rc) < 0.5), dice_whole=dice(expert > 0, auto > 0),
                dice_ET=dice(e_et, a_et), dice_RC=dice(e_rc, a_rc) if rc_present else np.nan)


def main():
    P = paths()
    man = pd.read_csv(P["work"]["manifest"])
    rows = []
    for sid in man.scan_id:
        f = Path(P["work"]["cache"]) / f"{sid}.npz"
        if not f.exists():
            continue
        with np.load(f) as z:
            if "mask_expert" not in z.files:
                continue
            ex = z["mask_expert"]
            for name, key in [("M1", "mask_M1"), ("OOF", "mask_OOF")] + [(f"M2:{k}", f"mask_M2_{k}") for k in range(5)]:
                if key in z.files:
                    rows.append(dict(scan_id=sid, mask_source=name, **errors(ex, z[key])))
    out = Path(P["work"]["tables"]) / "segmentation_errors.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    print(df.groupby("mask_source")[["false_ET", "missed_small_ET", "cavity_error", "dice_whole", "dice_ET"]].mean())
    print("wrote", out)


if __name__ == "__main__":
    main()
