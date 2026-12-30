"""Review preparation, follow-up (28 Dec 2026): SHA-256 of every source file cited in REVIEW_PREP_2.md (read only).
IDs N01.. are new; S.. refer to SOURCES.csv of REVIEW_PREP.md.
Run: ~/venvs/gate0/bin/python -I -B sources_2.py <out_dir>"""
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd

H = Path.home()
G0 = "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/"
SRC = [
    ("N01", "Downloads/Paper2_NCA_source.zip", "paper source named Paper2_NCA_source.zip on the Mac (Step 0)"),
    ("N02", "paper2_radiogenomics/papaer/Paper2_NCA_source (1).zip", "paper source, copy in papaer/ (Step 0)"),
    ("N03", "paper2_radiogenomics/papaer/new/Paper2_NCA_source (2).zip", "newest paper source on the Mac (= S01; Step 0, Q1, Q3)"),
    ("N04", "paper2_datacheck/alptdg/UCSF_PostopGlioma_Table S1 R1 V5.0_UNBLINDED_FINAL.xlsx", "original UCSF-ALPTDG clinical file (Q1)"),
    ("N05", G0 + "checksums/SHA256SUMS_data", "Gate 0 data checksums: lists the clinical file (Q1)"),
    ("N06", G0 + "split/v2/manifest.csv", "Gate 0 manifest, read by column name only (Q1)"),
    ("N07", G0 + "tables/scans.parquet", "Gate 0 first_exam flags (Q1)"),
    ("N08", G0 + "tables/strata_dev.parquet", "Gate 0 development strata (= S38; Q1)"),
    ("N09", G0 + "tables/LOCKED_heldout_strata.parquet", "Gate 0 held-out strata (= S39; Q1)"),
    ("N10", G0 + "tables/age_dev.parquet", "Gate 0 development age (Q1 4c)"),
    ("N11", G0 + "tables/LOCKED_heldout_age.parquet", "Gate 0 held-out age (Q1 4c)"),
    ("N12", G0 + "code/gate0_kit_and_project_src.tar.gz", "Gate 0 code snapshot: same clinical.py, cohorts.py, cohorts.yaml, tables.py (Q1)"),
    ("N13", "paper2_radiogenomics/src/radiogenomics/clinical.py", "scan_clinical: since_surgery_days (Q1)"),
    ("N14", "paper2_radiogenomics/src/radiogenomics/cohorts.py", "read_clinical / cohort_rows: raw copy of the clinical columns (Q1)"),
    ("N15", "paper2_radiogenomics/configs/cohorts.yaml", "column map of the clinical file (Q1)"),
    ("N16", "paper2_radiogenomics/lambda_gate0/g0/tables.py", "first-examination rule (= S52; Q1)"),
    ("N17", "paper2_radiogenomics/lambda_gate12/mac/prepare_bundle_gate12.py", "development visit 1 = Gate 0 first_exam (Q1)"),
    ("N18", "paper2_radiogenomics/lambda_final/mac/prepare_final_bundle.py", "held-out visit 1 = Gate 0 first_exam (Q1)"),
    ("N19", "paper2_datacheck/appendix_b/appendix_b.py", "UCSD-PTGBM first scan = time point _01 (Q1)"),
    ("N20", "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx", "UCSD-PTGBM clinical file (= S40; Q1)"),
    ("N21", "paper2_radiogenomics/lambda_gate0/g0/gate0.py", "Gate 0 time-since-surgery strata, lines 529-531 (Q1)"),
    ("N22", "paper2_radiogenomics/lambda_gate12/mac/addendum_gate12.py", "Gates 1-2 addendum strata, lines 70-79 (Q1)"),
    ("N23", "paper2_radiogenomics/lambda_final/mac/phase_b.py", "TSS_CUT line 48; strata_block; e_kc_block (= S06; Q1, Q3)"),
    ("N24", "paper2_radiogenomics/lambda_final/mac/phaseb_lib.py", "section_C, B and SEED (= S07; Q1, Q3)"),
    ("N25", "paper2_radiogenomics/lambda_amend/mac/amend_analyses.py", "development E, load, thresholds, analysis_C (= S43; Q1, Q3)"),
    ("N26", "paper2_radiogenomics/lambda_amend/g12/stats.py", "bootstrap, AUROC, DeLong, Youden (Q1, Q3)"),
    ("N27", "paper2_final_prelaunch/second_stage/fit_second_stage.py", "final second-stage fit (= S44; Q1)"),
    ("N28", "paper2_final_prelaunch/second_stage/frozen_20261210/SHA256SUMS", "frozen second-stage models (= S45; Q1)"),
    ("N29", "paper2_final_prelaunch/second_stage/frozen_20261210/E_model1.joblib", "frozen E model 1 (Q1)"),
    ("N30", "paper2_final_prelaunch/second_stage/frozen_20261210/E_model2_primary.joblib", "frozen E model 2 (Q1)"),
    ("N31", "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv", "development pass c (= S14; Q1, Q3)"),
    ("N32", "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf/detinf_predictions.csv", "development pass d (= S15; Q3)"),
    ("N33", "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_errors.csv", "pass c error table, read by amend_analyses.load (Q3)"),
    ("N34", "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf/detinf_errors.csv", "pass d error table, read by amend_analyses.load (Q3)"),
    ("N35", "paper2_stage6_results/FINAL/rq3_radiomics_predictions.csv", "development radiomics / volumes, out-of-fold masks (Q3)"),
    ("N36", "paper2_amend_results/FINAL/rq3_radiomics_predictions_indep.csv", "development radiomics / volumes, independent masks (Q3)"),
    ("N37", "paper2_amend_results/FINAL/REPORT_AMEND_DEV.md", "development report: section C, E (= S19; Q1, Q3)"),
    ("N38", "paper2_final_results/FINAL_final_20261218_2210_rerun1/REPORT_FINAL.md", "final report: section 11, 15 (= S42; Q1, Q3)"),
    ("N39", "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv", "final predictions (= S02; Q1, Q3)"),
    ("N40", "paper2_amend_results/FINAL/final_thresholds_deterministic.json", "frozen thresholds (= S03; Q3)"),
    ("N41", G0 + "split/v2/patients.csv", "held-out labels, read by column (= S04; Q1, Q3)"),
    ("N42", "paper2_amend_bundle/inputs/labels_dev.csv", "development labels (= S27 content; Q1, Q3)"),
    ("N43", "paper2_gate12_bundle/inputs/labels_dev.csv", "development labels (= S27; Q1)"),
    ("N44", "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv", "UCSD-PTGBM labels and first scans (= S05; Q1, Q3)"),
    ("N45", "paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md", "Table S5 rules (= S36; Q1)"),
    ("N46", "paper2_final_results/post_hoc_treatment_strata_20261220/table.md", "Table S5 values (Q1)"),
    ("N47", "paper2_radiogenomics/review_prep/REVIEW_PREP.md", "first report (not edited)"),
    ("N48", "paper2_radiogenomics/review_prep/logit_changes.csv", "first report, B1: held-out keys used (H01-H26, H28-H47)"),
]
MEMBERS = [("N03a", "N03", "main.tex"), ("N03b", "N03", "supplementary.tex"),
           ("N01a", "N01", "main.tex"), ("N01b", "N01", "supplementary.tex")]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def main(out):
    rows = []
    path = {}
    for i, rel, what in SRC:
        p = H / rel
        path[i] = p
        rows.append(dict(id=i, path="~/" + rel, used_for=what, sha256=sha(p.read_bytes()) if p.exists() else "NOT FOUND"))
    for i, parent, member in MEMBERS:
        with zipfile.ZipFile(path[parent]) as z:
            rows.append(dict(id=i, path=f"{member} inside {rows[[r['id'] for r in rows].index(parent)]['path']}",
                             used_for="paper text (Step 0)" if parent == "N01" else "paper text cited in this report",
                             sha256=sha(z.read(member))))
    D = pd.DataFrame(rows)
    D.to_csv(Path(out) / "SOURCES_2.csv", index=False)
    print(D[["id", "sha256"]].assign(sha256=D.sha256.str[:16]).to_string(index=False))
    if (D.sha256 == "NOT FOUND").any():
        sys.exit("some sources not found")


if __name__ == "__main__":
    main(sys.argv[1])
