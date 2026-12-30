"""Amendment A (draft): Mac check of the conversion + preprocessing of the independent nnU-Net's training cases.

  python check_conversion.py --raw <BraTS 2024 raw folder of the 594> --add <additional raw folder> \
      --pre902 <Paper 1 Dataset902 nnUNetPlans_3d_fullres> --plans plans_825.json --lists lists --n 3 --work <empty dir>
Environment: PYTHONPATH with Paper 1's brats_pipeline and its nnU-Net fork (as nnunet/prepare_dataset.py).
  1. N of the 594 training cases, converted from the raw BraTS files with Paper 1's own function
     (link_or_copy_case: t1n, t1c, t2w, t2f + channel 4 = clip(t1c - t1n, 0)) and preprocessed with the regenerated plans
     (plans_825.json) through nnU-Net's preprocessing, must give EXACTLY Paper 1's preprocessed files (Dataset902:
     segmentation array and properties bit-identical; image array identical up to float32 rounding of the z-score
     normalisation (max abs difference <= 1e-5 z-units; Paper 1 preprocessed on another machine). This shows that the 231 additional cases, converted the same way,
     are on the same footing as the 594 reused files.
  2. N of the 231 additional Missouri cases, same conversion and preprocessing: 5 channels, float32, 1 mm spacing.
  Both: channel 4 equals clip(t1c - t1n, 0) recomputed independently here (nibabel, float32).
Writes <work>/conversion_check.json; exit 1 if any check fails. Training cases only (no UCSF/UCSD case is in the lists)."""
import argparse
import json
import os
import pickle
import shutil
import sys
from pathlib import Path

import numpy as np

TOL = 1e-5      # z-score units: float32 rounding of nnU-Net's per-image z-score (mean/std summed on another machine)
NAME = {907: "Dataset907_ConvCheck594", 908: "Dataset908_ConvCheck231"}


def read_b2nd(f):
    import blosc2
    return np.asarray(blosc2.open(urlpath=str(f), mode="r")[:])


def same(a, b):
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return isinstance(b, (list, tuple)) and len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(np.asarray(a), np.asarray(b))
    return a == b


def build(did, cases, src_dir, plans, raw, pre, procs):
    from brats_pipeline.data.conversion_utils import link_or_copy_case, save_dataset_json
    from nnunetv2.experiment_planning.plan_and_preprocess_api import preprocess
    import nibabel as nib
    r = raw / NAME[did]
    (r / "imagesTr").mkdir(parents=True, exist_ok=True)
    (r / "labelsTr").mkdir(parents=True, exist_ok=True)
    ch4 = {}
    for c in cases:
        d = Path(src_dir) / c
        m = {0: d / f"{c}-t1n.nii.gz", 1: d / f"{c}-t1c.nii.gz", 2: d / f"{c}-t2w.nii.gz", 3: d / f"{c}-t2f.nii.gz"}
        link_or_copy_case(c, m, d / f"{c}-seg.nii.gz", r / "imagesTr", r / "labelsTr", "copy")
        t1n = np.asanyarray(nib.load(str(m[0])).dataobj).astype(np.float32)
        t1c = np.asanyarray(nib.load(str(m[1])).dataobj).astype(np.float32)
        got = np.asanyarray(nib.load(str(r / "imagesTr" / f"{c}_0004.nii.gz")).dataobj).astype(np.float32)
        ch4[c] = bool(np.array_equal(got, np.clip(t1c - t1n, 0, None)))
    save_dataset_json(r, NAME[did], "conversion check (training cases only)", len(cases))
    p = pre / NAME[did]
    p.mkdir(parents=True, exist_ok=True)
    pl = json.loads(Path(plans).read_text())
    pl["dataset_name"] = NAME[did]
    (p / "nnUNetPlans.json").write_text(json.dumps(pl, indent=1))
    shutil.copy(r / "dataset.json", p / "dataset.json")
    preprocess([did], "nnUNetPlans", ["3d_fullres"], [procs])
    return p / "nnUNetPlans_3d_fullres", ch4


def main():
    ap = argparse.ArgumentParser()
    for k in ("raw", "add", "pre902", "plans", "lists", "work"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--processes", type=int, default=3)
    a = ap.parse_args()
    work = Path(a.work)
    if work.exists() and any(work.iterdir()):
        raise SystemExit(f"{work} must be empty")
    os.environ["nnUNet_raw"], os.environ["nnUNet_preprocessed"] = str(work / "raw"), str(work / "pre")
    os.environ.setdefault("nnUNet_results", str(work / "results"))
    raw, pre = work / "raw", work / "pre"
    L = Path(a.lists)
    tr = L.joinpath("train_594.txt").read_text().split()[:a.n]
    ad = L.joinpath("additional_231.txt").read_text().split()[:a.n]
    res = dict(train_594=[], additional_231=[])
    # 1. reproduces Paper 1's preprocessed files
    out, ch4 = build(907, tr, a.raw, a.plans, raw, pre, a.processes)
    for c in tr:
        ref, new = Path(a.pre902), out
        x0, x1 = read_b2nd(ref / f"{c}.b2nd"), read_b2nd(new / f"{c}.b2nd")
        dmax = float(np.abs(x0.astype(np.float64) - x1).max()) if x0.shape == x1.shape else float("inf")
        seg = np.array_equal(read_b2nd(ref / f"{c}_seg.b2nd"), read_b2nd(new / f"{c}_seg.b2nd"))
        pr = same(pickle.load(open(ref / f"{c}.pkl", "rb")), pickle.load(open(new / f"{c}.pkl", "rb")))
        res["train_594"].append(dict(case=c, channel4_is_clip_t1c_minus_t1n=ch4[c],
                                     image_max_abs_diff_vs_paper1=dmax, image_bit_identical=bool(dmax == 0),
                                     image_identical_within_float32_rounding=bool(dmax <= TOL),
                                     seg_identical_to_paper1=seg, properties_identical_to_paper1=pr))
    # 2. additional cases: same conversion, same format
    out, ch4 = build(908, ad, a.add, a.plans, raw, pre, a.processes)
    for c in ad:
        x = read_b2nd(out / f"{c}.b2nd")
        p = pickle.load(open(out / f"{c}.pkl", "rb"))
        res["additional_231"].append(dict(case=c, channel4_is_clip_t1c_minus_t1n=ch4[c], channels=int(x.shape[0]),
                                          dtype=str(x.dtype), spacing=[float(s) for s in p["spacing"]],
                                          ok=bool(ch4[c] and x.shape[0] == 5 and x.dtype == np.float32
                                                  and np.allclose(p["spacing"], 1.0))))
    ok = all(r["channel4_is_clip_t1c_minus_t1n"] and r["image_identical_within_float32_rounding"] and
             r["seg_identical_to_paper1"] and r["properties_identical_to_paper1"] for r in res["train_594"]) and \
        all(r["ok"] for r in res["additional_231"])
    res["ALL_PASSED"] = bool(ok)
    (work / "conversion_check.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1), flush=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
