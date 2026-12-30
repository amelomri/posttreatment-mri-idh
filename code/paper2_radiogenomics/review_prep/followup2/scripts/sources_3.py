"""Writes SOURCES_3.csv (review preparation, follow-up 2, 28 Dec 2026): ID, path, role, SHA-256 of every input cited in
REVIEW_PREP_3.md. Read only. Stops if any input that a script hashed (s1_dev_sources.csv, s1_heldout_sources.csv,
s2_sources.csv) is missing here or has another SHA-256 now.
Run: ~/venvs/gate0/bin/python -I -B sources_3.py <followup2 folder>
"""
import hashlib
import sys
import zipfile
from pathlib import Path

import pandas as pd

H = Path.home()
K = H / "paper2_radiogenomics"
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
RR = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
PH = H / "paper2_final_results/post_hoc_treatment_strata_20261220"
GB = H / "paper2_gate12_bundle/inputs"
AB = H / "paper2_amend_bundle/inputs"
MJ = H / "paper2_gate12_results/MERGED/jobs"
ZIP = H / "Downloads/Paper2_NCA_source_LATEST.zip"

ROWS = [
    ("T01", ZIP, "paper source of 24 Dec 2026 (Step 0); read in place, not copied"),
    ("T02", K / "lambda_gate12/mac/addendum_gate12.py", "frozen development strata code (lines 53-91)"),
    ("T03", H / "paper2_gate12_results/MERGED/REPORT_ADDENDUM.md", "frozen development strata report (section 3)"),
    ("T04", G0 / "tables/strata_dev.parquet", "Gate 0 development strata table (since_surgery_days, rt/chemo)"),
    ("T05", K / "lambda_final/mac/phase_b.py", "frozen Phase B code (TSS_CUT line 48; strata_block 205-232)"),
    ("T06", K / "lambda_final/mac/phaseb_lib.py", "frozen Phase B library (B, SEED; fci)"),
    ("T07", GB / "dev_scans.csv", "Gates 1-2 bundle: development examinations"),
    ("T08", GB / "ages_dev.csv", "Gates 1-2 bundle: ages"),
    ("T09", GB / "labels_dev.csv", "Gates 1-2 bundle: development labels (D keys)"),
    ("T10", GB / "gate0_oof_alptdg.csv", "Gates 1-2 bundle: Gate 0 out-of-fold predictions"),
    ("T11", GB / "splits_v2.json", "Gates 1-2 bundle: frozen split"),
    ("T12", GB / "SHA256SUMS_inputs", "Gates 1-2 bundle checksums"),
    ("T13", GB / "gate12_lock.json", "Gates 1-2 lock (code SHA-256)"),
    ("T14", K / "lambda_gate12/g12/evaluate.py", "frozen Gates 1-2 kit"),
    ("T15", K / "lambda_gate12/g12/inputs.py", "frozen Gates 1-2 kit"),
    ("T16", K / "lambda_gate12/g12/stats.py", "frozen statistics (identical to lambda_amend/g12/stats.py)"),
    ("T17", K / "lambda_gate12/g12/common.py", "frozen Gates 1-2 kit"),
    ("T18", K / "lambda_gate12/g12/jobs.py", "frozen Gates 1-2 kit"),
    ("T19", K / "lambda_gate12/configs/gate12.yaml", "frozen Gates 1-2 configuration (2,000 resamples, seed 2026)"),
]
for k in range(5):
    for s in range(3):
        ROWS.append((f"T20_f{k}_s{s}", MJ / f"train__armA__true__f{k}_s{s}/oof_predictions.csv",
                     "arm A out-of-fold predictions (Gates 1-2 merged run)"))
ROWS += [
    ("T21", RR / "predictions_all_conditions.csv", "frozen final predictions (= S02, N39)"),
    ("T22", RR / "REPORT_FINAL.md", "frozen final report (section 7; section 15) (= S42, N38)"),
    ("T23", G0 / "tables/LOCKED_heldout_strata.parquet", "Gate 0 held-out strata table (= S39, N09)"),
    ("T24", G0 / "split/v2/patients.csv", "Gate 0 split, labels (read by column; = S04, N41)"),
    ("T25", H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json", "frozen thresholds (= S03, N40)"),
    ("T26", K / "lambda_amend/g12/stats.py", "frozen statistics (amendment kit)"),
    ("T27", PH / "RULES.md", "frozen post hoc rules of Table S5 (= S36, N45)"),
    ("T28", PH / "part2_table.py", "frozen code of Table S5"),
    ("T29", PH / "table.csv", "frozen Table S5 values (cited in the supplement, 1c1db923...)"),
    ("T30", PH / "table.md", "frozen Table S5 (= N46)"),
    ("T31", AB / "amend_lock.json", "amendment lock"),
    ("T32", H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv",
     "development pass c predictions (= S14, N31)"),
    ("T33", AB / "gate0_oof_alptdg.csv", "amendment bundle: Gate 0 out-of-fold predictions"),
    ("T34", AB / "labels_dev.csv", "amendment bundle: development labels (identical to T09)"),
    ("T35", G0 / "tables/pyradiomics_dev.parquet", "Gate 0 first examinations (metadata columns only)"),
    ("T36", RR / "primary.csv", "frozen held-out primary AUROCs"),
    ("T37", H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv",
     "UCSD-PTGBM labels (= S05, N44)"),
    ("T38", K / "data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx", "UCSD-PTGBM clinical file"),
    ("T39", G0 / "split/v2/manifest.csv", "split manifest (raw RT / chemo values; no label column read; = N06)"),
    ("T40", K / "src/radiogenomics/clinical.py", "frozen scan_clinical (= N13)"),
    ("T41", K / "review_prep/followup/date_serials_other_columns.csv", "REVIEW_PREP_2: the 13 values"),
    ("T42", K / "review_prep/followup/REVIEW_PREP_2.md", "REVIEW_PREP_2 report (lower bounds, E sensitivity)"),
    ("T43", K / "review_prep/followup/e_model1_sensitivity.csv", "REVIEW_PREP_2: E sensitivity values"),
    ("T44", K / "DECISIONS_LOG.md", "decisions log, read only (lines 1852-1876: Table S5 run and footnote); "
                                    "live file, hash as of this report"),
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


out = Path(sys.argv[1])
rows = [(i, str(p).replace(str(H), "~"), role, sha(p)) for i, p, role in ROWS]
with zipfile.ZipFile(ZIP) as z:
    for i, m in (("T01a", "main.tex"), ("T01b", "supplementary.tex")):
        rows.append((i, f"{str(ZIP).replace(str(H), '~')} :: {m}", "member of T01",
                     hashlib.sha256(z.read(m)).hexdigest()))
S3 = pd.DataFrame(rows, columns=["id", "path", "role", "sha256"])
have = dict(zip([str(p) for _, p, _ in ROWS], S3.sha256[:len(ROWS)]))
for f in ("s1_dev_sources.csv", "s1_heldout_sources.csv", "s2_sources.csv"):
    for r in pd.read_csv(out / f).itertuples():
        if r.path not in have:
            sys.exit(f"STOP: {r.path} ({f}) not in SOURCES_3")
        if have[r.path] != r.sha256:
            sys.exit(f"STOP: {r.path} SHA-256 changed since {f} was written")
m = dict(zip(S3.id, S3.sha256))
if not (m["T01a"].startswith("079961b4226f8be0") and m["T01b"].startswith("7199dc0e709fce8f")):
    sys.exit("STOP: paper version differs")
S3.to_csv(out / "SOURCES_3.csv", index=False)
print(f"SOURCES_3.csv: {len(S3)} rows; every script input listed with the same SHA-256")
