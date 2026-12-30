"""Mac only: the two file lists of L1R (lossless re-orientation of the UCSD-PTGBM inputs to LPS voxel order; option 1
approved by the investigator on 11 Dec 2026). File names and SHA-256 values only: no image, mask or label is opened.

  lists/reorient_list.tsv    the 5 files (t1n, t1c, t2w, t2f, expert_mask) of the first examination of each of the 178
                             UCSD-PTGBM patients: source (relative to the UCSD data root), its SHA-256 from the L1
                             manifest, and the copy (lps/<scan_id>/<same file name>)
  lists/alptdg_dev_files.tsv the 5 files of the 380 UCSF-ALPTDG development examinations (frozen amendment inputs
                             dev_scans.csv, paths only): their headers give the development voxel order
  lists/LISTS_PROVENANCE.json SHA-256 of every source table

Sources: the L1 manifests of run L1_20261211_1534 (path, sha256, timepoint_id, suffix); the UCSD appendix B table,
columns patient_id and first_scan only (usecols; the same table and columns as prepare_final_bundle.py); the frozen
dev_scans.csv (scan_id and the five path columns).
  ~/venvs/gate0/bin/python -I make_lists_L1R.py
"""
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

H = Path.home()
KIT = Path(__file__).resolve().parent.parent
L1 = H / "paper2_final_results/L1/L1_20261211_1534"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv"
DEV = H / "paper2_amend_bundle/inputs/dev_scans.csv"
DEV_SHA = "180b59e970542ff9c4751bf2cccf8c4d7246294c110373d13210ae1e0f2bc70c"   # amendment SHA256SUMS_inputs
PACKAGES = ("images_segmentations", "brats_gli2024_test")
KINDS = {"T1pre": "t1n", "T1post": "t1c", "T2": "t2w", "FLAIR": "t2f", "BraTS_tumor_seg": "expert_mask"}
ORDER = ["t1n", "t1c", "t2w", "t2f", "expert_mask"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    if not (L1 / "DONE").exists():
        sys.exit(f"L1 run not complete: {L1}")
    if sha(DEV) != DEV_SHA:
        sys.exit("dev_scans.csv differs from the frozen amendment inputs")
    U = pd.read_csv(APPB, usecols=["patient_id", "first_scan"])
    if len(U) != 178 or U.patient_id.nunique() != 178 or U.first_scan.nunique() != 178:
        sys.exit(f"appendix B: {len(U)} rows, expected 178 patients with one first examination each")
    rows = []
    for p in PACKAGES:
        M = pd.read_csv(L1 / f"manifest_{p}.tsv", sep="\t", usecols=["path", "sha256", "timepoint_id", "suffix"])
        M = M[M.timepoint_id.isin(U.first_scan) & M.suffix.isin(KINDS)]
        for r in M.itertuples():
            rows.append(dict(scan_id=r.timepoint_id, kind=KINDS[r.suffix], source=f"{p}/{r.path}",
                             l1_sha256=r.sha256, copy=f"lps/{r.timepoint_id}/{Path(r.path).name}"))
    R = pd.DataFrame(rows)
    n = R.groupby("scan_id").kind.nunique()
    if len(R) != 890 or R.duplicated(["scan_id", "kind"]).any() or len(n) != 178 or (n != 5).any():
        sys.exit(f"{len(R)} files for {len(n)} examinations; expected 890 = 178 x 5, one of each kind")
    if R["copy"].duplicated().any() or (R["copy"].map(lambda s: Path(s).name) != R.source.map(lambda s: Path(s).name)).any():
        sys.exit("copy names not unique or not equal to the source names")
    R["k"] = R.kind.map(ORDER.index)
    R = R.sort_values(["scan_id", "k"]).drop(columns="k")
    out = KIT / "lists"
    out.mkdir(exist_ok=True)
    R.to_csv(out / "reorient_list.tsv", sep="\t", index=False)
    D = pd.read_csv(DEV, usecols=["scan_id"] + ORDER)
    if len(D) != 380 or not D.scan_id.str.startswith("UCSF-ALPTDG__").all():
        sys.exit("dev_scans.csv: expected 380 UCSF-ALPTDG development examinations")
    V = D.melt(id_vars="scan_id", value_vars=ORDER, var_name="kind", value_name="path")
    V["k"] = V.kind.map(ORDER.index)
    V = V.sort_values(["scan_id", "k"]).drop(columns="k")
    V.to_csv(out / "alptdg_dev_files.tsv", sep="\t", index=False)
    prov = dict(written=pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
                l1_run=L1.name, l1_manifests={p: sha(L1 / f"manifest_{p}.tsv") for p in PACKAGES},
                appendix_b=dict(file=str(APPB), sha256=sha(APPB), columns_read=["patient_id", "first_scan"]),
                dev_scans=dict(file=str(DEV), sha256=DEV_SHA, columns_read=["scan_id"] + ORDER),
                reorient_list=dict(rows=len(R), examinations=int(R.scan_id.nunique()),
                                   per_package=R.source.str.split("/").str[0].value_counts().to_dict(),
                                   sha256=sha(out / "reorient_list.tsv")),
                alptdg_dev_files=dict(rows=len(V), examinations=int(V.scan_id.nunique()),
                                      sha256=sha(out / "alptdg_dev_files.tsv")))
    (out / "LISTS_PROVENANCE.json").write_text(json.dumps(prov, indent=1) + "\n")
    print(json.dumps(prov, indent=1))


if __name__ == "__main__":
    main()
