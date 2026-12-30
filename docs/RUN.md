# How the study was run

This page gives the order in which the code ran, from the split to the final report, as the code and the locks
record it, and the inputs each step expects. It describes what was done; it is not a one-command pipeline.

## Before you start

- **Data.** No data are included. Obtain the datasets from their providers ([DATA_ACCESS.md](DATA_ACCESS.md)).
- **Folders.** `code/` repeats the folders of the computer that ran the study: `code/paper2_radiogenomics/` was the
  project folder, and `code/paper2_final_results/`, `code/paper2_final_prelaunch/` and `code/paper2_*_bundle/inputs/`
  were the results, pre-launch and input folders from which further code ran. The scripts refer to these folders
  relative to the home folder (for example `~/paper2_radiogenomics`, `~/paper2_final_bundle`). To rerun a step, place
  the folders in your home folder or change the paths in the stage's `config.sh` and in
  `code/paper2_radiogenomics/configs/paths.yaml`.
- **Environments.** The package versions of each environment are in [`environment/`](../environment/).
- **GPU steps.** The training and inference steps ran on rented cloud instances with one NVIDIA A100-SXM4-40GB GPU
  each. The launch scripts (`go_*.sh`, `mac/lambda_api.py`, `stop_*.sh`, `status_*.sh`) call the cloud provider's
  API with the user's own key, kept outside the repository; on another provider, run each kit's `remote/` script on
  the GPU machine directly.
- **Locks.** Each stage writes, or checks, a lock that records the SHA-256 of its protocol, code and inputs, and stops
  if any of them differs. The locks are in [`protocol/`](../protocol/), described in
  [PROTOCOL_HASHES.md](../protocol/PROTOCOL_HASHES.md).
- **Internal names** (Gate 0, Stage 6, Phase A, ...) are explained in [NAME_MAP.md](NAME_MAP.md).
- **Data and identifiers.** The scripts expect your own copy of the data, with the providers' identifiers, and a
  split file. Some code files, and all protocol texts, are redacted copies in which patient identifiers are replaced
  by codes (`PID0001`, `EXAM0001`, ...; see [REDACTIONS.md](../protocol/REDACTIONS.md)). They show the exact logic
  that was run, but they will not run on real data until the codes are replaced by your own identifiers. See also
  the end of this page.

Paths below are relative to `code/paper2_radiogenomics/` unless they start with `code/`.

## 1. Radiomics feasibility analysis and split (`lambda_gate0`)

Inputs: UCSF-ALPTDG and UCSF-PDGM images, expert masks and clinical tables, at the paths of `configs/paths.yaml` and
`configs/cohorts.yaml`. The driver `lambda_gate0/mac/run_all.sh` runs steps 1 to 5 in this order and stops at the first
failed check.

1. Local preparation: `lambda_gate0/mac/setup_mac_env.sh` (local radiomics environment), then
   `lambda_gate0/mac/1_prepare_bundle.sh` (input bundle of the cloud run).
2. `lambda_gate0/mac/2_run_on_lambda.sh` starts `lambda_gate0/remote/pipeline.sh` on a cloud instance. In order:
   `remote/setup_env.sh`; `g0.verify_data split` (first split); for each collection `g0.verify_data`,
   `g0.image_checks` and `g0.extract` (PyRadiomics and volumetric features; `remote/get_pdgm.sh` downloads UCSF-PDGM
   from TCIA); `g0.dup_check` (duplicate check); `g0.resplit` (final split); `g0.leakcheck split`; `g0.tables`;
   `g0.leakcheck tables`; `g0.gate0 --selftest`; `g0.gate0 --mode shuffled` (shuffled labels); `g0.parta_checks`.
3. `lambda_gate0/mac/3_part_a_report.sh`: report of the preparation part; it runs
   `lambda_gate0/mac/2b_mac_checks_tabpfn.sh` (self-test and shuffled-label runs repeated locally with TabPFN).
4. `lambda_gate0/mac/4_prereg_freeze.sh`: `finalize_prereg.py` completes the protocol with the frozen split and the
   final counts, then the protocol is frozen and `g0.lock` writes the lock
   (`protocol/paper2_gate0_lambda/gate0v6_20261129_1213/gate0_lock.json`).
5. `lambda_gate0/mac/5_gate0_true.sh`: checks the lock, then the radiomics feasibility decision on the true labels
   (runs once).

## 2. Development stage: leakage control, interim futility and longitudinal-loss selection (`lambda_gate12`)

Inputs (bundle, built locally): split file, development labels, ages, mask eligibility and the out-of-fold radiomics
predictions of step 1; development images and masks on the cloud storage.

1. `lambda_gate12/mac/prepare_bundle_gate12.py`: input bundle.
2. `lambda_gate12/mac/freeze_gate12.sh`: freezes the protocol section and writes the lock
   (`protocol/paper2_gate12_bundle/inputs/gate12_lock.json`).
3. `lambda_gate12/mac/go_gate12.sh` and `go_worker_gate12.sh` launch the main and helper instances, which run
   `lambda_gate12/remote/run.sh` (`remote/setup_env.sh`, then `g12/scheduler.py`, `g12/worker.py`, `g12/train.py`):
   shuffled-label training (leakage control) and five-fold training of every deep model.
4. `lambda_gate12/mac/fetch_gate12.sh`, `results_gate12.sh` and `g12/merge.py`: results copied back and merged.
5. `lambda_gate12/mac/addendum_gate12.py`: analyses of the addendum on secondary comparisons and strata.

## 3. Final model specification (`lambda_stage6`)

1. `lambda_stage6/mac/prepare_bundle_stage6.py` and `lambda_stage6/mac/freeze_stage6.sh` (lock
   `protocol/paper2_stage6_bundle/inputs/stage6_lock.json`).
2. `lambda_stage6/mac/go_stage6.sh` and `go_worker_stage6.sh` run `lambda_stage6/remote/run.sh` (`g12/stage6.py`):
   out-of-fold automatic masks from the five fold models, the 15 segmentation-robust runs, then the model list and the
   development analyses of the masks and of the volumetric explanations (`post__rq3`, `post__xai`).
3. `lambda_stage6/mac/analyse_stage6.sh` runs `stage6_mac.py` (classical refits, thresholds) and `report_stage6.py`.
   SHA-256 of the final classical models: `protocol/paper2_stage6_results/FINAL/SHA256_final_models.txt`.

## 4. Segmentation-robustness amendment and evaluation addendum (`lambda_amend`)

1. `lambda_amend/mac/prepare_bundle_amend.py`, `lambda_amend/mac/freeze_amend.sh` and `freeze_amendment.sh`
   (amendment lock: `protocol/paper2_amend_bundle/amend_lock.before_addendum_20261207_100616.json`).
2. Independent nnU-Net: `lambda_amend/nnunet/prepare_dataset.py`, `fingerprint_825.py` and `check_conversion.py`
   locally, then `lambda_amend/mac/go_nnunet.sh` runs `lambda_amend/nnunet/run_nnunet.sh` and `train_all.py` on an
   instance (825 BraTS 2024 scans; the case lists are not included).
3. `lambda_amend/mac/go_amend.sh` and `go_worker_amend.sh` run `lambda_amend/remote/run.sh`: deterministic
   re-inference and the independent masks of the development patients.
4. `lambda_amend/mac/analyse_amend.sh` runs `amend_mac.py`, `amend_analyses.py`, `thresholds_det.py` (frozen decision
   thresholds: `protocol/paper2_amend_results/FINAL/final_thresholds_deterministic.json`), `stage6_vs_det.py`,
   `qc_indep_report.py` and `report_amend.py`.
5. `lambda_amend/mac/freeze_addendum.sh`: freezes the evaluation addendum and writes the evaluation addendum lock
   (`protocol/paper2_amend_bundle/inputs/amend_lock.json`).

## 5. Second-stage models

`code/paper2_final_prelaunch/second_stage/fit_second_stage.py`: second-stage models of analyses E and K-c, fitted on the
development patients and frozen (SHA-256 list: `protocol/paper2_final_prelaunch/second_stage/frozen_20261210/SHA256SUMS`).

## 6. Final evaluation (`lambda_final` and its preparation)

Preparation (no held-out or external result is read):

1. `lambda_L1/`: download and format check of the UCSD-PTGBM data on an instance (`remote/run_L1.sh`,
   `remote/l1_check.py`).
2. `lambda_L1R/`: lossless reorientation of the UCSD-PTGBM inputs (`remote/run_L1R.sh`, `remote/reorient.py`).
3. `lambda_final/mac/check_age_schema.py` and `extract_ucsd_age.py`: UCSD-PTGBM ages.
4. `lambda_final/mac/prepare_final_bundle.py`: label-free input bundle (identifiers, paths, mask eligibility, ages).
5. `lambda_final/mac/prescan_fs.py` and `code/paper2_final_prelaunch/audit_separation_ids_only.py`: checks that no
   held-out label reaches the cloud storage.
6. `lambda_final/mac/rehearsal_all.sh`: full rehearsal on development data (`rehearsal_*.py`, `rehearsal_*.sh`).
7. `lambda_final/mac/freeze_code.sh`: code freeze and final evaluation lock (`protocol/paper2_final_bundle/inputs/final_lock.json`;
   earlier locks and code freeze records in `protocol/paper2_final_prelaunch/`).
8. `lambda_L2S/`: replacement of three superseded amendment input files on the cloud storage (after the first stop of
   the integrity check).

Phase A, blinded inference (cloud; no IDH or molecular label on the instances):

9. `lambda_final/mac/go_final.sh` starts `lambda_final/remote/run_final.sh` on the main and helper instances:
   `fin/a0.py` and `fin/a0_rad.py` (integrity check), `fin/a1_masks.py` (automatic masks), `fin/a2_infer.py`
   (deep-model inference), `fin/a3_radiomics.py` (radiomics and volumetric features), `fin/gather.py`.
   `watch_final.sh`, `status_final.sh` and `stop_final.sh` follow and stop the instances.
10. `lambda_final/mac/a4_record.py`: every returned output is checked and hashed (checksum list:
    `protocol/paper2_final_results/L2/final_20261218_2210/shared/PHASE_A/SHA256SUMS`).

Phase B, unblinded analysis (local):

11. `lambda_final/mac/phase_b.py` with `lambda_final/mac/phaseb_lib.py`, under the one-time markers
    `protocol/paper2_final_results/PHASE_B_STARTED` and `PHASE_B_RERUN_STARTED`: the final report and the tables in
    `results/paper2_final_results/FINAL_final_20261218_2210_rerun1/`.

## 7. Post hoc analyses (after the final evaluation)

- Treatment strata: `code/paper2_final_results/post_hoc_treatment_strata_20261220/part0_check_inputs.sh`, then
  `part1_inspect_coding.py`, then `part2_table.py`, with the definitions recorded beforehand
  (`protocol/paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md`).
- Figures: `code/paper2_final_results/figures_20261221/make_figures.py`.
- Architectural ablations: `lambda_ablation_20261228/kit/mac/prepare_bundle_ablation.py`, `check_cpu.py`,
  `dryrun_ablation.py`, `freeze_ablation.sh` (lock `protocol/paper2_ablation_bundle/inputs/ablation_lock.json`),
  `go_ablation.sh` (runs `kit/remote/run.sh` on the instances), `copyback_ablation.sh`, then `analyse_ablation.py`.
  The dated code copy is `lambda_ablation_20261228/src`, `configs` and `models`.
- Checks for the revision: `review_prep/*/scripts/`.

## Where the paper's tables come from

| Paper | File in `results/` |
|---|---|
| Table 3, AUROC (95% CI) column (held-out set) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/primary.csv` |
| Fig. 7 and the Brier column of Table 5 (external calibration: intercept, slope, Brier score; deciles) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/calibration_ucsd.csv`, `calibration_deciles_*.csv` (same folder), `paper2_final_results/figures_20261221/fig_b_calibration_values.csv` |
| Section 4.2, net benefit (held-out set) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/decision_curve_heldout.csv` |
| Section 4.5, pre-operative imaging (UCSF-PDGM vs UCSF-ALPTDG) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/rq1.csv` |
| Table 6, Tables S8 and S9 (architectural ablations) | `paper2_ablation_results/ANALYSIS/auroc_*.csv`, `stability_*.csv` (same folder) |
| Table S5 (treatment strata) | `paper2_final_results/post_hoc_treatment_strata_20261220/table.csv` and `table.md` |
| Table S3 note (deterministic vs mixed-precision inference) | `paper2_amend_results/FINAL/deterministic_vs_mixed_precision.csv` |
| Development analyses (supporting tables) | `paper2_amend_results/FINAL/decision_curve_dev.csv`, `stage6_vs_deterministic.csv`, `rq3_radiomics_checks_indep.csv` (same folder); `paper2_stage6_results/FINAL/rq3_radiomics_checks.csv`, `xai_volumetric.csv` (same folder) |

The other values of Tables 3 to 5 and of the supplement (sensitivity and specificity, formal comparisons, stability
under automatic masks, single-error corrections, second-stage models) are in the final report, which is not included
because it also lists per-patient values. It is available from the corresponding author on reasonable request, subject
to the dataset usage agreements; its SHA-256 is in [PROTOCOL_HASHES.md](../protocol/PROTOCOL_HASHES.md).

## Redacted code files

The code files that contained patient identifiers (in comments, examples, exclusion rules or fixed checks) are
included as redacted copies, listed in [REDACTIONS.md](../protocol/REDACTIONS.md) with the SHA-256 of each original.
The code SHA-256 values recorded in the locks can be recomputed only from the original files, which are available
from the corresponding author on reasonable request, subject to the dataset usage agreements.
