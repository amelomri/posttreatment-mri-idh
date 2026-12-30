"""Amendment A, fix of 2026-12-04: dataset fingerprint of the 825 training cases with nnU-Net's own tool (Mac only).

nnU-Net's trainer copies <nnUNet_preprocessed>/Dataset905_IndepPost/dataset_fingerprint.json into its output folder at
the start of training (a record; training itself uses the plans). prepare_dataset.py did not write it, so the run of
2026-12-04 18:50 stopped one minute after the start. This script:
  1. builds nnUNet_raw/Dataset909_Fingerprint825 from the RAW images of the 825 cases (lists/train_594.txt +
     lists/additional_231.txt; Duke, Indiana, Missouri only) with Paper 1's conversion (link_or_copy_case, symlinks:
     t1n, t1c, t2w, t2f + channel 4 = clip(t1c - t1n, 0));
  2. runs nnU-Net's DatasetFingerprintExtractor on it -> --out (lists/dataset_fingerprint_825.json);
  3. checks: shapes after cropping and spacings of the 594 equal Paper 1's Dataset902 fingerprint (same cases);
     re-planning with nnU-Net's ExperimentPlanner from this fingerprint vs nnunet/plans_825.json (every difference listed).
  PYTHONPATH=<Paper 1 nnU-Net fork>:<Paper 1 code> nnUNet_raw=<empty> nnUNet_preprocessed=<empty> \
  python fingerprint_825.py --raw594 <BraTS2024 raw> --add <training_data_additional> --dataset902 <Dataset902 folder> \
                            --plans plans_825.json --lists lists --out lists/dataset_fingerprint_825.json"""
import argparse
import csv
import json
import os
import shutil
from pathlib import Path

ID, NAME = 909, "Dataset909_Fingerprint825"


def diff(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += diff(a.get(k), b.get(k), f"{path}/{k}")
        return out
    return [] if a == b else [path]


def main():
    ap = argparse.ArgumentParser()
    for k in ("raw594", "add", "dataset902", "plans", "lists", "out"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--processes", type=int, default=6)
    a = ap.parse_args()
    from brats_pipeline.data.conversion_utils import link_or_copy_case, save_dataset_json
    from nnunetv2.experiment_planning.dataset_fingerprint.fingerprint_extractor import DatasetFingerprintExtractor
    from nnunetv2.experiment_planning.experiment_planners.default_experiment_planner import ExperimentPlanner
    L = Path(a.lists)
    tr = L.joinpath("train_594.txt").read_text().split()
    ad = L.joinpath("additional_231.txt").read_text().split()
    sites = {r["case"]: r["Site"] for r in csv.DictReader(open(L / "cases_825.csv"))}
    bad = [c for c in tr + ad if sites.get(c) not in ("Duke", "Indiana", "Missouri")]
    if bad or len(tr) != 594 or len(ad) != 231 or len(set(tr + ad)) != 825:
        raise SystemExit(f"case lists wrong: {len(tr)} / {len(ad)}; not Duke/Indiana/Missouri: {bad[:5]}")
    raw, pre = Path(os.environ["nnUNet_raw"]), Path(os.environ["nnUNet_preprocessed"])
    r = raw / NAME
    shutil.rmtree(r, ignore_errors=True)
    (r / "imagesTr").mkdir(parents=True)
    (r / "labelsTr").mkdir(parents=True)
    for src, cases in ((Path(a.raw594), tr), (Path(a.add), ad)):
        for c in cases:
            d = src / c
            link_or_copy_case(c, {0: d / f"{c}-t1n.nii.gz", 1: d / f"{c}-t1c.nii.gz", 2: d / f"{c}-t2w.nii.gz",
                                  3: d / f"{c}-t2f.nii.gz"}, d / f"{c}-seg.nii.gz", r / "imagesTr", r / "labelsTr",
                              "symlink")
    save_dataset_json(r, NAME, "fingerprint of the 825 training cases (independent model)", len(tr) + len(ad))
    print("raw cases:", len(list((r / "labelsTr").glob("*.nii.gz"))), flush=True)
    (pre / NAME).mkdir(parents=True, exist_ok=True)
    fp = DatasetFingerprintExtractor(ID, a.processes, verbose=False).run(overwrite_existing=True)
    Path(a.out).write_text(json.dumps(fp, indent=1))
    ids = sorted(tr + ad)                                     # nnU-Net's case order (sorted identifiers)
    n = len(fp["spacings"])
    # check 1: the 594 against Paper 1's fingerprint of the 1,350 (sorted identifiers too)
    p902 = Path(a.dataset902)
    f902 = json.loads((p902 / "dataset_fingerprint.json").read_text())
    i902 = sorted(p.stem for p in (p902 / "nnUNetPlans_3d_fullres").glob("*.pkl"))
    pos = {c: i for i, c in enumerate(i902)}
    me = {c: i for i, c in enumerate(ids)}
    shp = sum(list(fp["shapes_after_crop"][me[c]]) == list(f902["shapes_after_crop"][pos[c]]) for c in tr)
    spc = sum(all(abs(x - y) < 1e-6 for x, y in zip(fp["spacings"][me[c]], f902["spacings"][pos[c]])) for c in tr)
    # check 2: re-planning from this fingerprint vs plans_825.json
    ExperimentPlanner(ID).plan_experiment()
    new = json.loads((pre / NAME / "nnUNetPlans.json").read_text())
    ref = json.loads(Path(a.plans).read_text())
    d = [k for k in diff(ref, new) if k != "/dataset_name"]
    c3 = diff(ref["configurations"].get("3d_fullres"), new["configurations"].get("3d_fullres"))
    print(json.dumps(dict(cases=n, expected=825, shapes_594_equal_dataset902=f"{shp}/594",
                          spacings_594_equal_dataset902=f"{spc}/594", replanned_differences=d,
                          replanned_3d_fullres_differences=c3), indent=1), flush=True)
    for k in d:                                              # show the values that differ (top-level keys)
        top = k.split("/")[1]
        print(f"--- {top}\n plans_825.json: {json.dumps(ref.get(top))[:600]}\n re-planned    : {json.dumps(new.get(top))[:600]}")


if __name__ == "__main__":
    main()
