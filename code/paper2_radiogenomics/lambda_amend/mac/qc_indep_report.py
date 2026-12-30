"""QC of the independent nnU-Net masks (amendment A) vs the Stage 4 eligible-fold masks, Mac only, descriptive.
Reads only QC tables of DEVELOPMENT examinations (refuses any examination not in dev_scans.csv): no image, label or
prediction. Run after results_amend.sh has copied the nnU-Net run (no checkpoints) to the Mac.
  PYTHONPATH=<kit> G12_INPUTS=~/paper2_amend_bundle/inputs python mac/qc_indep_report.py \
      ~/paper2_amend_results/nnunet_runs/<run id> ~/paper2_gate12_results/MERGED/masks"""
import glob
import sys
from pathlib import Path

import pandas as pd

from g12 import inputs

run, s4 = Path(sys.argv[1]), Path(sys.argv[2])
dev = inputs.scans()                                   # development examinations only (held-out refused)
q = pd.read_csv(run / "masks_indep" / "qc_indep.csv")
bad = sorted(set(q.scan_id) - set(dev.scan_id))
if bad:
    raise SystemExit(f"qc_indep.csv has examinations outside the development set: {bad[:5]}")
s = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(str(s4 / "qc_M*.csv")))])
s = s[s.scan_id.isin(dev.scan_id)]
dq, ds = (pd.to_numeric(x.dice_whole_vs_expert, errors="coerce") for x in (q, s))
f = lambda d: f"median {d.median():.3f} (IQR {d.quantile(.25):.3f} to {d.quantile(.75):.3f}; n = {d.notna().sum()})"
print(f"independent nnU-Net run {run.name}")
print(f"- development examinations: {len(dev)} ({dev.patient_id.nunique()} patients); masks produced: {len(q)} "
      f"({q.patient_id.nunique()} patients); missing: {len(set(dev.scan_id) - set(q.scan_id))}")
print(f"- QC passed: {int(q.qc_pass.sum())} of {len(q)}; labels valid: {int(q.labels_ok.sum())}; not empty: "
      f"{int(q.not_empty.sum())}; Dice not computable: {int(dq.isna().sum())}")
fl = q[~q.qc_pass.astype(bool)]
if len(fl):
    print("- flagged: " + "; ".join(f"{r.scan_id} (labels {r.labels}, voxels {r.lesion_voxels}, Dice {r.dice_whole_vs_expert})"
                                    for r in fl.itertuples()))
print(f"- whole-lesion Dice vs expert, all {len(q)} examinations: {f(dq)}")
m = q.merge(s[["scan_id", "dice_whole_vs_expert", "source"]], on="scan_id", suffixes=("_indep", "_s4"))
a, b = (pd.to_numeric(m[f"dice_whole_vs_expert_{k}"], errors="coerce") for k in ("indep", "s4"))
print(f"- same {len(m)} examinations as Stage 4 ({m.patient_id.nunique()} patients):")
print(f"    independent nnU-Net: {f(a)}")
print(f"    Stage 4 masks (eligible-fold M2 {int(m.source.str.startswith('M2').sum())} + M1 "
      f"{int(m.source.eq('M1').sum())}): {f(b)}")
k = m.source.str.startswith("M2")
print(f"    eligible-fold M2 only: independent {f(a[k])}; eligible-fold {f(b[k])}")
dd = a - b
print(f"    paired difference (independent - Stage 4): {f(dd)}; independent higher in {int((dd > 0).sum())}, "
      f"equal {int((dd == 0).sum())}, lower in {int((dd < 0).sum())}")
rl = run / "logs" / "run.log"
if rl.exists():
    print("- run.log QC line: " + next((l.split("=====")[-1].strip() for l in rl.read_text().splitlines()
                                       if "QC:" in l), "not found"))
