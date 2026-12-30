"""Steps 2 and 3 at real size on the REAL UCSF-ALPTDG file names and clinical workbook (local test).

  python tests/local/check_real_names.py <test_folder> <UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip>

Builds <test_folder>/realnames/: every file of the zip as an empty file (names only, read from the zip's index; the
images are not extracted) + the real workbook, and the UCSF-PDGM layout as empty files from the PDGM metadata. Then
runs radiogenomics.cohorts and radiogenomics.splits with the project's real cohorts.yaml and checks the result.
"""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pandas as pd
import yaml

PROJECT = Path(__file__).resolve().parents[2]
T, Z = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
R = T / "realnames"
shutil.rmtree(R, ignore_errors=True)
A, D = R / "data/UCSF-ALPTDG", R / "data/UCSF-PDGM"
for d in (A, D, R / "configs"):
    d.mkdir(parents=True)

with zipfile.ZipFile(Z) as z:
    for n in z.namelist():
        p = A / n
        if n.endswith("/"):
            p.mkdir(parents=True, exist_ok=True)
        elif n.endswith(".xlsx"):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(z.read(n))
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
meta = pd.read_csv(PROJECT / "data_metadata/UCSF-PDGM-metadata_v5.csv", encoding="latin-1")
for i in meta.ID:   # TCIA layout: PID1494_nifti/PID1494_T1.nii.gz; follow-up PID1877_FU003d_nifti
    b, _, fu = i.partition("_")
    case = f"UCSF-PDGM-{int(b.split('-')[-1]):04d}" + ("_" + fu if fu else "")
    (D / f"{case}_nifti").mkdir()
    for s in ("T1", "T1c", "T2", "FLAIR", "tumor_segmentation", "brain_segmentation"):
        (D / f"{case}_nifti" / f"{case}_{s}.nii.gz").touch()
shutil.copy(PROJECT / "data_metadata/UCSF-PDGM-metadata_v5.csv", D)

for n in ("cohorts.yaml", "experiments.yaml", "preprocessing.yaml", "model.yaml"):
    shutil.copy(PROJECT / "configs" / n, R / "configs" / n)
p = yaml.safe_load((PROJECT / "configs/paths.yaml").read_text())
p["data_root"] = str(R / "data")
p["work"] = {k: str(R / v) for k, v in p["work"].items()}
(R / "configs/paths.yaml").write_text(yaml.safe_dump(p, sort_keys=False))

env = dict(os.environ, PAPER2_CONFIG_DIR=str(R / "configs"), PYTHONPATH=str(PROJECT / "src"))
for mod in ("radiogenomics.cohorts", "radiogenomics.splits"):
    print(f"--- {mod}")
    subprocess.run([sys.executable, "-m", mod], env=env, check=True, cwd=PROJECT)

W = R / "work"
man = pd.read_csv(W / "manifest.csv", dtype={"patient_key": str})
sk = pd.read_csv(W / "manifest_skipped.csv")
pat = pd.read_csv(W / "patients.csv")
links = pd.read_csv(W / "patient_links.csv", dtype=str)
sp = json.loads((W / "splits.json").read_text())
n = man.groupby("cohort").size().to_dict()
assert n == {"UCSF-ALPTDG": 596, "UCSF-PDGM": 495}, n
assert not (sk.cohort == "UCSF-ALPTDG").any(), sk[sk.cohort == "UCSF-ALPTDG"]
assert len(links) == 62, len(links)
a = man[man.cohort == "UCSF-ALPTDG"]
assert a.groupby("patient_key").size().eq(2).all() and a.patient_key.nunique() == 298
for s in sorted(set(pat.split) - {"excluded"}):
    for g in ("UCSF-ALPTDG", "UCSF-PDGM"):
        have = set(pat[(pat.split == s) & (pat.cohort_group == g)].subtype) & {0, 1, 2}
        assert have == {0, 1, 2}, (s, g, have)
both = pat[pat.cohort_group == "both"]
print("\nreal names OK: ALPTDG 596 scans / 298 patients, nothing skipped; PDGM 495; links", len(links),
      "| patients", len(pat), "| excluded (no IDH)", (pat.split == "excluded").sum(),
      "| genotype conflicts", len(sp.get("excluded_conflicts", [])),
      "| paired", len(both), "subtypes", both.subtype.value_counts().sort_index().to_dict(),
      "| every fold and the held-out set have all 3 classes in both cohorts")
