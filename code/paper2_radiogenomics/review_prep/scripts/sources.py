"""Review preparation (28 Dec 2026): SHA-256 of every source file cited in REVIEW_PREP.md (read only).
Run: ~/venvs/gate0/bin/python -I -B sources.py <out_dir>"""
import hashlib
import sys
from pathlib import Path

import pandas as pd

H = Path.home()
SRC = [
    ("S01", "papaer/new/Paper2_NCA_source (2).zip", "paper source archive (main.tex, supplementary.tex)", "paper2_radiogenomics"),
    ("S02", "paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv", "final per-condition predictions (B1, B2, B7)", ""),
    ("S03", "paper2_amend_results/FINAL/final_thresholds_deterministic.json", "frozen thresholds (B1, B2)", ""),
    ("S04", "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split/v2/patients.csv", "split v2 with labels (read by column; B1, B2, B5)", ""),
    ("S05", "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv", "UCSD-PTGBM labels, frozen Appendix B (B1, B2, B5)", ""),
    ("S06", "paper2_radiogenomics/lambda_final/mac/phase_b.py", "frozen Phase B code (B1, B4, B5)", ""),
    ("S07", "paper2_radiogenomics/lambda_final/mac/phaseb_lib.py", "frozen Phase B library, section_C / section_D (B1, B4)", ""),
    ("S08", "paper2_gate12_results/MERGED/REPORT_GATE1.md", "development Gate 1 report (A, B3)", ""),
    ("S09", "paper2_gate12_results/MERGED/REPORT_GATE2.md", "development Gate 2 report (A, B3)", ""),
    ("S10", "paper2_gate12_results/gate12_20261130_1451/run/logs/scheduler.log", "main run scheduler log: jobs running in parallel (A)", ""),
    ("S11", "paper2_gate12_results/gate12_20261130_1451/run/calibration.json", "pre-run timing calibration (A)", ""),
    ("S12", "paper2_radiogenomics/DECISIONS_LOG.md", "decision log (A price, B6, B8)", ""),
    ("S13", "paper2_radiogenomics/lambda_gate12/config.sh", "MAX_PRICE=1.99 (A)", ""),
    ("S14", "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv", "development pass c: expert / out-of-fold masks (B7)", ""),
    ("S15", "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf/detinf_predictions.csv", "development pass d: independent masks (B7)", ""),
    ("S16", "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_ablation.csv", "inference-time region ablation (A)", ""),
    ("S17", "paper2_amend_results/amend_20261204_1440/run/REPORT_AMEND_RUN.md", "pass c runtime and cost (A)", ""),
    ("S18", "paper2_amend_results/amendindep_20261205_1503/run/REPORT_AMEND_RUN.md", "pass d runtime and cost (A)", ""),
    ("S19", "paper2_amend_results/FINAL/REPORT_AMEND_DEV.md", "amendment development report (A, B4, B5)", ""),
    ("S20", "paper2_radiogenomics/src/radiogenomics/models/region_token.py", "model code: ablation switches (A)", ""),
    ("S21", "paper2_radiogenomics/configs/model.yaml", "model config: abl1 / abl2 variants (A)", ""),
    ("S22", "paper2_radiogenomics/lambda_gate12/configs/gate12.yaml", "Gates 1-2 variant list (A)", ""),
    ("S23", "paper2_radiogenomics/lambda_gate12/g12/scheduler.py", "variant-to-architecture map (A)", ""),
    ("S24", "paper2_radiogenomics/src/radiogenomics/data.py", "crop = lesion box of the mask (A)", ""),
    ("S25", "paper2_final_prelaunch/DATA_SAFETY_CHECK_2026-12-12.md", "checkpoint sizes (A)", ""),
    ("S26", "paper2_gate12_bundle/inputs/gate0_oof_alptdg.csv", "Gate 0 out-of-fold predictions (B3)", ""),
    ("S27", "paper2_gate12_bundle/inputs/labels_dev.csv", "development labels (B3, B5)", ""),
    ("S28", "paper2_stage6_results/FINAL/REPORT_STAGE6_DEV.md", "stage 6 development report (B3)", ""),
    ("S29", "paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_20261130_001154.md", "protocol v6 freeze, 30 Nov (B8)", ""),
    ("S30", "paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_090405.md", "Gates 1-2 freeze, 30 Nov (B8)", ""),
    ("S31", "paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_095431.md", "stage 6 freeze, 2 Dec 09:54 (B8)", ""),
    ("S32", "paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_124541.md", "stage 6 re-freeze, 2 Dec 12:45 (B8)", ""),
    ("S33", "paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_addendum_20261207_100616.md", "frozen protocol with amendment and addendum (B4, B6, B8)", ""),
    ("S34", "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_2026-12-10.md", "operational specifications (B4, B8)", ""),
    ("S35", "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_SUPPLEMENT_2026-12-11.md", "specifications supplement (B4)", ""),
    ("S36", "paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md", "post hoc strata rules (B4, B8)", ""),
    ("S37", "paper2_final_results/figures_20261221/fig_c_age_by_idh_values.csv", "age by IDH, paper figure input (B5)", ""),
    ("S38", "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables/strata_dev.parquet", "time since surgery, development (B5)", ""),
    ("S39", "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables/LOCKED_heldout_strata.parquet", "time since surgery, held-out (B5)", ""),
    ("S40", "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx", "UCSD-PTGBM clinical file (B5)", ""),
    ("S41", "paper2_radiogenomics/src/radiogenomics/data_checks.py", "UCSD time-since-surgery definition, line 195 (B5)", ""),
    ("S42", "paper2_final_results/FINAL_final_20261218_2210_rerun1/REPORT_FINAL.md", "final report (B5, B6)", ""),
    ("S43", "paper2_radiogenomics/lambda_amend/mac/amend_analyses.py", "development E / K-c cross-fitting (B6)", ""),
    ("S44", "paper2_final_prelaunch/second_stage/fit_second_stage.py", "final second-stage fit (B6)", ""),
    ("S45", "paper2_final_prelaunch/second_stage/frozen_20261210/SHA256SUMS", "frozen second-stage models (B6)", ""),
    ("S46", "paper2_amend_results/nnunet_runs/nnunet_20261204_2303/SHA256SUMS", "independent nnU-Net run: development masks (B7)", ""),
    ("S47", "paper2_code_release_review/CODE_RELEASE_REPORT.md", "code-release report (C)", ""),
    ("S48", "paper2_code_release.zip", "code-release package, not approved (C)", ""),
    ("S49", "paper2_gate12_results/gate12_20261130_1451/run/logs/pip_freeze.txt", "deep environment versions (A, C)", ""),
    ("S50", "paper2_gate12_rehearsal/MERGED_W/jobs/train__armA__true__f0_s0/metrics.json", "Mac CPU rehearsal fit (A)", ""),
    ("S51", "paper2_gate12_results/MERGED/REPORT_ADDENDUM.md", "Gates 1-2 addendum report (B4, B5)", ""),
    ("S52", "paper2_radiogenomics/lambda_gate0/g0/tables.py", "first examination ordered by since_surgery_days (B5)", ""),
]


def main(out):
    rows = []
    for i, rel, what, base in SRC:
        p = (H / base / rel) if base else (H / rel)
        rows.append(dict(id=i, path="~/" + str(p.relative_to(H)), used_for=what,
                         sha256=hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "NOT FOUND"))
    D = pd.DataFrame(rows)
    D.to_csv(Path(out) / "SOURCES.csv", index=False)
    print(D[["id", "sha256"]].assign(sha256=D.sha256.str[:16]).to_string(index=False))
    print("missing:", int((D.sha256 == "NOT FOUND").sum()))


if __name__ == "__main__":
    main(sys.argv[1])
