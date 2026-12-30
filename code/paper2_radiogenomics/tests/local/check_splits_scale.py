"""Step 3 (splits) at the real cohort sizes, without images: all 495 real UCSF-PDGM patients with their real labels,
and a SIMULATED UCSF-ALPTDG of 298 patients x 2 scans with the WHO 2021 counts of its data paper (80 glioblastoma,
9 IDH-wildtype astrocytoma, 58 IDH-mutant astrocytoma, 62 oligodendroglioma; the other 89 are unknown in the paper's
text: simulated as 40 IDH-wildtype, 3 IDH-mutant without 1p/19q, 46 without IDH) and 62 PDGM links.
Checks that the stratified split runs and that every validation fold has all three classes in both cohorts (the best
epoch is chosen on the validation macro-AUC, which needs all three).
python tests/local/check_splits_scale.py <test_folder>"""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))
from radiogenomics.labels import resolve  # noqa: E402

T = Path(sys.argv[1]).expanduser() / "scale"
(T / "configs").mkdir(parents=True, exist_ok=True)
(T / "work").mkdir(parents=True, exist_ok=True)
for f in ("splits.json", "patients.csv"):
    (T / "work" / f).unlink(missing_ok=True)
p = yaml.safe_load((PROJECT / "configs/paths.yaml").read_text())
p["work"] = {k: str(T / v) for k, v in p["work"].items()}
(T / "configs/paths.yaml").write_text(yaml.safe_dump(p))

meta = pd.read_csv(PROJECT / "data_metadata/UCSF-PDGM-metadata_v5.csv", encoding="latin-1")
meta = meta[~meta.ID.str.contains("_FU")]
rows = []
for _, r in meta.iterrows():
    idh, cod = resolve(r["Final pathologic diagnosis (WHO 2021)"], r.IDH, r["1p/19q"])
    key = f"UCSF-PDGM-{int(r.ID.split('-')[-1]):04d}"
    rows.append(dict(cohort="UCSF-PDGM", scan_id=f"UCSF-PDGM__{key}", patient_key=key, idh=idh or "", codel=cod or ""))
rng = np.random.default_rng(0)
alp = ([("wildtype", "")] * 89 + [("mutant", "intact")] * 58 + [("mutant", "codeleted")] * 62     # 80 + 9 wildtype
       + [("wildtype", "")] * 40 + [("mutant", "")] * 3 + [("", "")] * 46)                         # the 89 others
alp_keys = []
for i, (idh, cod) in enumerate(alp, start=1):
    key = f"ALPTDG_{i:03d}"
    alp_keys.append((key, idh, cod))
    for tp in (1, 2):
        rows.append(dict(cohort="UCSF-ALPTDG", scan_id=f"UCSF-ALPTDG__{key}_{tp}", patient_key=key, idh=idh, codel=cod))
man = pd.DataFrame(rows)
man.to_csv(T / "work/manifest.csv", index=False)
pdgm = man[man.cohort == "UCSF-PDGM"]
links = []
for want, n in [(("wildtype", ""), 30), (("mutant", "intact"), 24), (("mutant", "codeleted"), 8)]:
    a = [k for k, i, c in alp_keys if (i, c) == want or (want[1] == "" and i == want[0])]
    b = pdgm[(pdgm.idh == want[0]) & ((pdgm.codel == want[1]) if want[1] else True)].patient_key.tolist()
    for x, y in zip(rng.choice(a, n, replace=False), rng.choice(b, n, replace=False)):
        links.append(dict(pdgm_key=y, alptdg_key=x))
pd.DataFrame(links).to_csv(T / "work/patient_links.csv", index=False)

env = dict(os.environ, PAPER2_CONFIG_DIR=str(T / "configs"), PYTHONPATH=str(PROJECT / "src"))
r = subprocess.run([sys.executable, "-m", "radiogenomics.splits"], env=env, capture_output=True, text=True)
if r.returncode:
    print(r.stdout[-3000:], r.stderr[-3000:])
    raise SystemExit("splits failed at the real size")
pat = pd.read_csv(T / "work/patients.csv")
man = pd.read_csv(T / "work/manifest.csv")
print(pat.groupby("split").size().to_string())
print("paired patients:", (pat.cohort_group == "both").sum(), "| held out:",
      ((pat.cohort_group == "both") & (pat.split == "heldout")).sum())
problems = []
for k in range(5):
    for coh in ("UCSF-PDGM", "UCSF-ALPTDG"):
        ids = set(man[man.cohort == coh].patient_id)
        f = pat[(pat.split == f"fold{k}") & pat.patient_id.isin(ids) & (pat.subtype >= 0)]
        cls = f.subtype.value_counts().to_dict()
        print(f"fold{k} {coh:12s} classes {dict(sorted(cls.items()))}")
        if len(cls) < 3:
            problems.append((k, coh, cls))
h = pat[(pat.split == "heldout")]
for coh in ("UCSF-PDGM", "UCSF-ALPTDG"):
    ids = set(man[man.cohort == coh].patient_id)
    print(f"held-out {coh:12s} classes", dict(sorted(h[h.patient_id.isin(ids)].subtype.value_counts().to_dict().items())))
if problems:
    raise SystemExit(f"validation folds without all three classes: {problems}")
print("real-size split OK")
