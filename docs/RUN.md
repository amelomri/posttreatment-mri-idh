# How the study was run

This page gives the order in which the code ran, from the split to the final report, as the code and the locks
record it, and the inputs each step expects. It describes what was done; it is not a one-command pipeline.

## Before you start

- **Data.** No data are included. Obtain the datasets from their providers ([DATA_ACCESS.md](DATA_ACCESS.md)).
- **Folders.** `code/` repeats the folders of the computer that ran the study: `code/paper2_radiogenomics/` was the
  project folder, and `code/paper2_final_results/`, `code/paper2_final_prelaunch/` and `code/paper2_*_bundle/inputs/`
  were the results, pre-launch and input folders from which further code ran. The scripts refer to these folders
  relative to the home folder (for example `~/paper2_radiogenomics`, `~/paper2_final_bundle`), so the folders must be
  rebuilt in your home folder; see [Folder layout](#folder-layout).
- **Environments.** See [Installing the environments](#installing-the-environments). The package versions are in
  [`environment/`](../environment/).
- **GPU steps.** The training and inference steps ran on rented cloud instances with one NVIDIA A100-SXM4-40GB GPU
  each. The launch scripts (`go_*.sh`, `mac/lambda_api.py`, `stop_*.sh`, `status_*.sh`) call the cloud provider's
  API with the user's own key, kept outside the repository; on another provider, run each kit's `remote/` script on
  the GPU machine directly.
- **Locks.** Each stage writes, or checks, a lock that records the SHA-256 of its protocol, code and inputs, and stops
  if any of them differs. The locks are in [`protocol/`](../protocol/), described in
  [PROTOCOL_HASHES.md](../protocol/PROTOCOL_HASHES.md).
- **Internal names** (Gate 0, Stage 6, Phase A, ...) are explained in [NAME_MAP.md](NAME_MAP.md).
- **Data and identifiers.** The scripts expect your own copy of the data, with the providers' identifiers, and a
  split file ([Split file](#split-file)). Some code files, and all protocol texts, are redacted copies in which
  patient identifiers are replaced by codes (`PID0001`, `EXAM0001`, ...; see [REDACTIONS.md](../protocol/REDACTIONS.md)).
  They show the exact logic that was run, but they will not run on real data until the codes are replaced by your own
  identifiers. See also the end of this page.
- **Segmentation models.** The five nnU-Net fold models of the earlier segmentation study and the independent nnU-Net
  are not included (weights or training code); their SHA-256 values are in
  [nnunet_sha256.json](../protocol/paper2_final_bundle/inputs/nnunet_sha256.json). See step 4.2.

Paths below are relative to `code/paper2_radiogenomics/` unless they start with `code/`.

## Installing the environments

Each kit builds its own environment with the script below; the package lists recorded during the study are in
[`environment/`](../environment/README.md), with the commands to install them on another computer (GPU or CPU).

| Step | Where | Environment built by | Recorded package list |
|---|---|---|---|
| 1, cloud part | cloud instance | `lambda_gate0/remote/setup_env.sh <venv> <outputs>`: `remote/requirements_gate0.txt`, PyRadiomics from its tag v3.1.0 and TabPFN 2.0.9, on the cloud image's system packages | `requirements-radiomics.txt` (record only; to reproduce, use `requirements-analysis-local.txt`) |
| 1, local part, and the local analyses (for example steps 3.3, 4.4, 5, 6.11 and 7) | local computer (CPU) | `lambda_gate0/mac/setup_mac_env.sh` (Python 3.10, `~/venvs/gate0`) | `requirements-analysis-local.txt` |
| local bundle preparation, checks and rehearsals of steps 2 to 6 (for example `lambda_gate12/mac/prepare_bundle_gate12.py`, `lambda_final/mac/prescan_fs.py`) | local computer (CPU) | `~/venvs/gate12`: `lambda_gate12/remote/requirements_gate12.txt` with the CPU builds of PyTorch 2.7.0 and torchvision 0.22.0 (no creation script in the repository) | `requirements-deep.txt` without its CUDA-only lines |
| 2, 3, 4.3, ablations | cloud GPU | `<kit>/remote/setup_env.sh <venv> <logs>` (`lambda_gate12`, `lambda_stage6`, `lambda_amend`, `lambda_ablation_20261228/kit`): PyTorch 2.7.0 and torchvision 0.22.0 from the CUDA 12.6 index, then `remote/requirements_<kit>.txt`, then `pip check` | `requirements-deep.txt` |
| 4.2, training of the independent nnU-Net | cloud GPU | `lambda_amend/nnunet/run_nnunet.sh` lines 56-61, with the earlier segmentation study's code (not included) | not recorded |
| 6, Phase A | cloud GPU | `lambda_final/remote/run_final.sh` builds both: the amendment environment (`lambda_amend/remote/setup_env.sh`) and the radiomics environment (`lambda_gate0/remote/setup_env.sh`) | `requirements-deep.txt`, `requirements-radiomics.txt` |

## Folder layout

The repository splits each folder of the study across `code/`, `protocol/` and `results/`. To rerun, merge the
folders of the same name under `code/`, `protocol/` and `results/` into one folder of that name in your home folder,
where it was during the study (for example `~/paper2_final_results`). Changing the paths in a stage's
`config.sh` and in `configs/paths.yaml` is not enough: many Python files use `Path.home()` and many shell scripts use
`$HOME` or `~/` directly.

```
~/paper2_radiogenomics/      code/paper2_radiogenomics + protocol/paper2_radiogenomics (project folder)
~/paper2_gate0_bundle/       code/paper2_gate0_bundle + protocol/paper2_gate0_bundle
~/paper2_gate0_lambda/       protocol/paper2_gate0_lambda (radiomics feasibility run folder)
~/paper2_gate12_bundle/      protocol/paper2_gate12_bundle
~/paper2_stage6_bundle/      protocol/paper2_stage6_bundle
~/paper2_stage6_results/     protocol/paper2_stage6_results + results/paper2_stage6_results
~/paper2_amend_bundle/       protocol/paper2_amend_bundle
~/paper2_amend_results/      protocol/paper2_amend_results + results/paper2_amend_results
~/paper2_final_prelaunch/    code/paper2_final_prelaunch + protocol/paper2_final_prelaunch
~/paper2_final_bundle/       code/paper2_final_bundle + protocol/paper2_final_bundle
~/paper2_final_results/      code/paper2_final_results + protocol/paper2_final_results + results/paper2_final_results
~/paper2_ablation_bundle/    protocol/paper2_ablation_bundle
~/paper2_ablation_results/   results/paper2_ablation_results
```

For example, `code/paper2_final_results/post_hoc_treatment_strata_20261220/part2_table.py` expects `RULES.md` beside
it, and that file is in `protocol/paper2_final_results/post_hoc_treatment_strata_20261220/`. Folders that hold only
per-patient files or run outputs (for example `~/paper2_gate12_results`) are not in the repository; the scripts create
them. On the cloud instances, the data, the code copies and the run folders are on the shared storage, under
`~/amel-filesystem/paper2/` (each kit's `config.sh`). The images of each collection are in one folder per collection
under `data_root` (`configs/paths.yaml`), in the providers' layout. In the project folder, the code that uses
`configs/paths.yaml` expects the nnU-Net fold models in `models/nnunet_v1/fold_<k>/checkpoint_final.pth`, next to the
included `plans.json` and `dataset.json`. The bundle preparation scripts read them from the earlier study's folders
(below). On the cloud instances they are read from `~/amel-filesystem/brats/run_kit_main/models/`
(`lambda_gate12/remote/run.sh` lines 99-102).

**Folders of the earlier segmentation study (not included).** The scripts also read the folders below. Supply
equivalent folders, or change the paths in the scripts and configuration files that name them.

- `~/paper_cmig`: the earlier study's folder. It holds its launch kit for the cloud instances
  (`run_kit/lambda_session`, with `models_md5_mac.txt`), its training code `brats_pipeline`, and its copy of
  nnU-Net v2 (`run_kit/tools/`). Read by `lambda_gate0/config.sh`, `lambda_amend/mac/go_nnunet.sh` and the
  `prepare_bundle_*.py` scripts.
- `~/DGX_amel_mirror_20261019`: local copy of the earlier study's results. The five nnU-Net fold models are read from
  `brats_v2_full/nnunet_data/nnUNet_results/Dataset902_BraTS2024Post/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_<k>/checkpoint_final.pth`,
  by `lambda_gate12/mac/prepare_bundle_gate12.py`, `lambda_stage6/mac/prepare_bundle_stage6.py`,
  `lambda_amend/mac/prepare_bundle_amend.py` and `tests/local/make_fake_data.py`.
- `~/brats_preprocessed`: the earlier study's preprocessed BraTS 2024 training cases
  (`Dataset902_BraTS2024Post/nnUNetPlans_3d_fullres`). It is the source of the 594 preprocessed training cases of the
  independent nnU-Net (`lambda_amend/mac/go_nnunet.sh`).
- `~/training_data_additional`: the 231 additional raw BraTS 2024 cases of the independent nnU-Net
  (`lambda_amend/mac/go_nnunet.sh`).
- `~/paper2_datacheck`: not from the earlier study but this study's data-check folder. It holds the providers'
  clinical tables, the label provenance rules (Appendix B) and their per-patient outputs. Read by
  `code/paper2_final_prelaunch/audit_separation_ids_only.py`, `lambda_gate12/mac/prepare_bundle_gate12.py` and
  `review_prep/` scripts. Its frozen configuration files are in `code/paper2_gate0_bundle/inputs/datacheck/frozen/`.

**Notes on frozen files.** These files are frozen (their SHA-256 values are recorded), so they are left as they are:

- `lambda_gate12/configs/gate12.yaml` line 74 says the bootstrap is "stratified by IDH (as Gate 0)". The "(as Gate 0)"
  part is wrong: the development-stage bootstrap is stratified by IDH (`lambda_gate12/g12/stats.py`), but the
  radiomics feasibility (Gate 0) bootstrap was not (`lambda_gate0/g0/stats.py`, 2000 resamples, seed 0).
- PyRadiomics was installed from its release tag v3.1.0 (commit 6a761c4). The code records the version reported by
  the package, `3.1.0a2.post8+g6a761c4`, and pip lists the installed package as `3.0.1a1`; both are that same v3.1.0
  release.
- Absolute paths of the original computer (`/Users/amel/...`) appear in some frozen files. Two are input files:
  `code/paper2_gate0_bundle/inputs/datacheck/frozen/configs/paths.yaml` (the data-check configuration kept with the
  frozen split) and `lambda_L2S/expected.json` (field `written_from`). If you reuse these files, replace those paths
  with your own. In the freeze and lock records under `protocol/`, such paths only record where the files were; leave
  them unchanged.

## Split file

The patient-level split is a JSON file, `splits.json`, copied into the input bundles of the later steps as
`splits_v2.json`. The first version is written by `src/radiogenomics/splits.py`; step 1 checks its SHA-256
(`g0.verify_data split`) and `g0.resplit` writes the final version 2 (after the duplicate check). The later steps read
it with `g12.inputs.split()`, which uses only `folds` and `heldout`. Every stage first checks the file's SHA-256
against `split_sha256` in its configuration (for example `lambda_gate12/configs/gate12.yaml` line 5), so a split of
your own needs its own SHA-256 there.

| Key | Type | Content |
|---|---|---|
| `folds` | list of 5 lists of strings | patient IDs of the development folds 0 to 4 |
| `heldout` | list of strings | patient IDs of the held-out set |
| `external` | list of strings | patient IDs of the external collections (test only) |
| `excluded_conflicts` | list of strings | patients excluded because their genotype disagrees between examinations |
| `suspected_duplicates_merged` | list of pairs of strings | suspected duplicates merged into one patient (`"<collection>:<provider key>"`) |
| `created` | string | date and time of writing (ISO 8601) |
| `seed` | integer | random seed of the split |
| `manifest_sha256` | string | SHA-256 of the scan manifest the split was built from |
| `parent_sha256` | string (version 2 only) | SHA-256 of version 1 |
| `rejected_by_image_check` | list of pairs of strings (version 2 only) | suspected links rejected by the duplicate check |

Patient IDs are the project's own patient IDs, one per patient over all collections. A minimal example with two
patients (codes, not real identifiers):

```json
{
 "created": "2026-01-01T00:00:00",
 "seed": 0,
 "manifest_sha256": "<SHA-256 of manifest.csv>",
 "folds": [["PID0001"], [], [], [], []],
 "heldout": ["PID0002"],
 "external": [],
 "excluded_conflicts": [],
 "suspected_duplicates_merged": []
}
```

## Quick check without data

`tests/local/` holds the local end-to-end test on synthetic scans (`make_fake_data.py`, `run_local_test.sh`,
`run_laptop_rehearsal.sh`). It was written for the study's computer. `make_fake_data.py` takes metadata rows of
UCSF-PDGM patients from your copy of that collection and links the five nnU-Net fold checkpoints (not included). The
scripts expect a test environment at `~/venvs/paper2_local`, and the `tests/local/README.md` they mention is not
included. These tests therefore do not run from the repository alone.

## 1. Radiomics feasibility analysis and split (`lambda_gate0`)

Inputs: UCSF-ALPTDG and UCSF-PDGM images, expert masks and clinical tables, at the paths of `configs/paths.yaml` and
`configs/cohorts.yaml`. The driver `lambda_gate0/mac/run_all.sh` runs steps 1 to 5 in this order and stops at the first
failed check.

1. Local preparation: `lambda_gate0/mac/setup_mac_env.sh` (local radiomics environment), then
   `lambda_gate0/mac/1_prepare_bundle.sh` (input bundle of the cloud run).
2. `lambda_gate0/mac/2_run_on_lambda.sh` starts `lambda_gate0/remote/pipeline.sh` on a cloud instance. In order:
   `remote/setup_env.sh`; `g0.verify_data split` (SHA-256 check of the frozen first split, written earlier by
   `src/radiogenomics/splits.py`); for each collection `g0.verify_data`,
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
   out-of-fold automatic masks from the five fold models, the 15 segmentation-robust runs, then the model list and two
   development analyses: RQ3, the predictions under the expert mask, the automatic mask and its single corrections
   (`post__rq3`), and the region-token explanation (`post__xai`).
3. `lambda_stage6/mac/analyse_stage6.sh` runs `stage6_mac.py` (classical refits, thresholds, radiomics checks of RQ3
   `rq3rad`, volumetric explanation `xaivol`) and `report_stage6.py`.
   SHA-256 of the final classical models: `protocol/paper2_stage6_results/FINAL/SHA256_final_models.txt`.

## 4. Segmentation-robustness amendment and evaluation addendum (`lambda_amend`)

1. `lambda_amend/mac/prepare_bundle_amend.py`, `lambda_amend/mac/freeze_amend.sh` and `freeze_amendment.sh`
   (amendment lock: `protocol/paper2_amend_bundle/amend_lock.before_addendum_20261207_100616.json`).
2. Independent nnU-Net: `lambda_amend/nnunet/prepare_dataset.py`, `fingerprint_825.py` and `check_conversion.py`
   locally, then `lambda_amend/mac/go_nnunet.sh` runs `lambda_amend/nnunet/run_nnunet.sh` and `train_all.py` on an
   instance (825 BraTS 2024 scans; the case lists are not included).
   **The training code of the independent nnU-Net is not in this repository.** It belongs to the earlier
   segmentation study: `train_all.py` and `run_nnunet.sh` (lines 56-61) call that study's launcher (`brats_pipeline`),
   its trainer `nnUNetTrainer_BratsV1` and its own copy of nnU-Net v2 (`nnUNet-master`), in an environment that was
   not recorded ([environment/README.md](../environment/README.md#independent-nnu-net)). The weights are not included
   either. The SHA-256 of the trained model is in
   [nnunet_sha256.json](../protocol/paper2_final_bundle/inputs/nnunet_sha256.json) (entry `independent`, next to
   the five fold models). Its masks are predicted and used by this study's code, which is included:
   - development patients: `lambda_amend/g12/masks_indep.py` (masks, run at the end of `run_nnunet.sh`),
     `lambda_amend/g12/detinf.py` (deterministic re-inference, pass d), `lambda_amend/mac/amend_mac.py`
     (radiomics features), `amend_analyses.py`, `qc_indep_report.py` and `qc_sensitivity_indep.py`;
   - final evaluation: `lambda_final/fin/a1_masks.py` (masks of the held-out and external examinations),
     `fin/conds.py` (mask conditions), `fin/a2_infer.py` and `fin/a3_radiomics.py`, then `mac/phase_b.py` with
     `mac/phaseb_lib.py`;
   - ablations: `lambda_ablation_20261228/kit/g12/ablation.py` and `kit/mac/analyse_ablation.py`.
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
- Checks for the revision: `review_prep/*/scripts/`. These post hoc scripts read private logs and files that are not
  in this repository (decision logs, the final report, per-patient outputs). They are included to show the exact
  computations, but they cannot be re-run from the repository alone.

## Where the paper's tables come from

| Paper | File in `results/` |
|---|---|
| Table 3, AUROC (95% CI) column (held-out set) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/primary.csv` |
| Fig. 7 and the Brier column of Table 5 (external calibration: intercept, slope, Brier score; deciles) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/calibration_ucsd.csv`, `calibration_deciles_*.csv` (same folder), `paper2_final_results/figures_20261221/fig_b_calibration_values.csv` |
| Section 3.2, net benefit (held-out set) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/decision_curve_heldout.csv` |
| Section 3.5, pre-operative imaging (UCSF-PDGM vs UCSF-ALPTDG) | `paper2_final_results/FINAL_final_20261218_2210_rerun1/rq1.csv` |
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
