"""Amendment A (draft of 2026-12-03): nnU-Net dataset of the independent segmentation model, 825 cases.

  python prepare_dataset.py --pre902 <Dataset902 nnUNetPlans_3d_fullres folder> --add <additional raw cases folder>
                            --plans <plans.json of the current models> --lists <lists folder> [--limit N]
Environment: nnUNet_raw, nnUNet_preprocessed (empty work folders), PYTHONPATH with Paper 1's brats_pipeline and its
nnU-Net fork. Steps:
  1. the 231 additional Missouri cases -> nnUNet_raw/Dataset906_IndepAdd with Paper 1's own conversion function
     (brats_pipeline.data.conversion_utils.link_or_copy_case: channels t1n, t1c, t2w, t2f, and t1gd_t1 = clip(t1c - t1n, 0));
  2. preprocessed with the plans REGENERATED on the 825 cases (nnunet/plans_825.json: nnU-Net ExperimentPlanner on
     their fingerprint; same 3d_fullres configuration as the current models; only dataset_name set here) through
     nnU-Net's own preprocessing (Dataset906 separately: nnU-Net empties its output folder before preprocessing);
  3. nnUNet_preprocessed/Dataset905_IndepPost/nnUNetPlans_3d_fullres = the 594 remaining training cases preprocessed
     for the current models (Dataset902, unchanged files) + the 231 from step 2; dataset.json (825 cases) + plans.
  4. (fix of 2026-12-04) dataset_fingerprint.json of the 825 cases (lists/dataset_fingerprint_825.json, made with
     nnU-Net's own extractor by fingerprint_825.py) -> Dataset905_IndepPost/dataset_fingerprint.json: nnU-Net's trainer
     copies it into its output folder at the start of training (the run of 2026-12-04 18:50 stopped without it).
No UCSF-ALPTDG or UCSD-PTGBM case is in the lists (Part C, conservative option); checked again here."""
import argparse
import json
import os
import shutil
from pathlib import Path

ID_ALL, NAME_ALL = 905, "Dataset905_IndepPost"
ID_ADD, NAME_ADD = 906, "Dataset906_IndepAdd"


def plans_for(src, name):
    p = json.loads(Path(src).read_text())
    p["dataset_name"] = name
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pre902", required=True)
    ap.add_argument("--add", required=True)
    ap.add_argument("--plans", required=True)
    ap.add_argument("--lists", required=True)
    ap.add_argument("--limit", type=int, default=0, help="rehearsal only: first N cases of each list")
    ap.add_argument("--processes", type=int, default=8)
    a = ap.parse_args()
    from brats_pipeline.data.conversion_utils import link_or_copy_case, save_dataset_json
    from nnunetv2.experiment_planning.plan_and_preprocess_api import preprocess
    L = Path(a.lists)
    tr = L.joinpath("train_594.txt").read_text().split()
    ad = L.joinpath("additional_231.txt").read_text().split()
    import csv
    sites = {r["case"]: r["Site"] for r in csv.DictReader(open(L / "cases_825.csv"))}
    bad = [c for c in tr + ad if sites.get(c) not in ("Duke", "Indiana", "Missouri")]
    if bad or len(tr) != 594 or len(ad) != 231 or len(set(tr + ad)) != 825:
        raise SystemExit(f"case lists wrong: {len(tr)} / {len(ad)}; not Duke/Indiana/Missouri: {bad[:5]}")
    if a.limit:
        tr, ad = tr[:a.limit], ad[:a.limit]
    raw, pre = Path(os.environ["nnUNet_raw"]), Path(os.environ["nnUNet_preprocessed"])
    # 1. raw additional cases (Paper 1's conversion)
    r6 = raw / NAME_ADD
    (r6 / "imagesTr").mkdir(parents=True, exist_ok=True)
    (r6 / "labelsTr").mkdir(parents=True, exist_ok=True)
    for c in ad:
        d = Path(a.add) / c
        link_or_copy_case(c, {0: d / f"{c}-t1n.nii.gz", 1: d / f"{c}-t1c.nii.gz", 2: d / f"{c}-t2w.nii.gz",
                              3: d / f"{c}-t2f.nii.gz"}, d / f"{c}-seg.nii.gz", r6 / "imagesTr", r6 / "labelsTr", "copy")
    save_dataset_json(r6, NAME_ADD, "BraTS 2024 additional training, Missouri (independent model)", len(ad))
    # 2. preprocessing with the existing plans (no planning)
    p6 = pre / NAME_ADD
    p6.mkdir(parents=True, exist_ok=True)
    (p6 / "nnUNetPlans.json").write_text(json.dumps(plans_for(a.plans, NAME_ADD), indent=1))
    shutil.copy(r6 / "dataset.json", p6 / "dataset.json")
    preprocess([ID_ADD], "nnUNetPlans", ["3d_fullres"], [a.processes])
    # 3. the 825-case dataset
    p5 = pre / NAME_ALL / "nnUNetPlans_3d_fullres"
    p5.mkdir(parents=True, exist_ok=True)
    for src, cases in ((Path(a.pre902), tr), (p6 / "nnUNetPlans_3d_fullres", ad)):
        for c in cases:
            for e in (".b2nd", "_seg.b2nd", ".pkl"):
                f = src / f"{c}{e}"
                if not f.exists():
                    raise SystemExit(f"missing preprocessed file {f}")
                t = p5 / f.name
                if not t.exists():
                    shutil.copy2(f, t)
    (pre / NAME_ALL / "nnUNetPlans.json").write_text(json.dumps(plans_for(a.plans, NAME_ALL), indent=1))
    r5 = raw / NAME_ALL
    r5.mkdir(parents=True, exist_ok=True)
    save_dataset_json(r5, NAME_ALL, "BraTS 2024 without UCSF and UCSD (independent model)", len(tr) + len(ad))
    shutil.copy(r5 / "dataset.json", pre / NAME_ALL / "dataset.json")
    fpf = L / "dataset_fingerprint_825.json"           # 4. read by the trainer at start-up (copied to its output)
    fp = json.loads(fpf.read_text())
    if len(fp.get("spacings", [])) != 825 or len(fp.get("shapes_after_crop", [])) != 825:
        raise SystemExit(f"{fpf}: not the fingerprint of the 825 cases")
    shutil.copy(fpf, pre / NAME_ALL / "dataset_fingerprint.json")
    n = len(list(p5.glob("*.pkl")))
    ref = json.loads(Path(a.plans).read_text())
    new = json.loads((pre / NAME_ALL / "nnUNetPlans.json").read_text())
    same = {k: v for k, v in ref.items() if k != "dataset_name"} == {k: v for k, v in new.items() if k != "dataset_name"}
    fpok = (pre / NAME_ALL / "dataset_fingerprint.json").read_bytes() == fpf.read_bytes()
    print(json.dumps(dict(cases=n, expected=len(tr) + len(ad), plans_identical_except_name=same,
                          fingerprint_825=fpok)), flush=True)
    if n != len(tr) + len(ad) or not same or not fpok:
        raise SystemExit("dataset incomplete or plans differ")


if __name__ == "__main__":
    main()
