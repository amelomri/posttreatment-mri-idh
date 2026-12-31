# Internal names and paper terms

The code, the configuration files and the frozen records keep their internal names. Renaming them would change the
files, break the recorded paths and invalidate the recorded SHA-256 values. This table maps each internal name to the
term used in the paper and its supplement.

## Stages and decision points

| Internal name (code, folders, file names) | Term in the paper |
|---|---|
| Gate 0, `g0`, `lambda_gate0`, `gate0_*` | radiomics feasibility analysis |
| Part A, Part B, Part C (inside the radiomics feasibility kit) | preparation (data checks, duplicate check, split), the decision on true labels, and the segmentation checks of the radiomics feasibility analysis |
| Stage 4, `stage4` jobs | leakage control (training with shuffled labels) |
| Gate 1 | interim futility analysis |
| Gate 2 | longitudinal-loss selection analysis |
| Gates 1–2, `g12`, `lambda_gate12`, `gate12_*` | development stage (training and out-of-fold evaluation of all deep models) |
| Stage 6, "final stage (development part)", `lambda_stage6`, `stage6_*` | final model specification (segmentation-robust model, out-of-fold masks, classical refits, thresholds) |
| amendment, `amend`, `lambda_amend`, `AMEND_*` | segmentation-robustness amendment |
| amendment A | independent nnU-Net (part of the segmentation-robustness amendment) |
| amendment B, deterministic re-inference, `det`, `detinf`, `post__detinf` | deterministic inference (part of the segmentation-robustness amendment; `g12/detinf.py`); frozen decision thresholds |
| pass c, pass d (`lambda_amend/mac/go_amend.sh`) | the two deterministic re-inference passes of the amendment: c with the eligible-fold masks (expert mask, automatic mask, single corrections, region ablation), d with the independent masks (expert mask, independent mask, single corrections) |
| rule B | the deterministic inference rule of amendment B; in the final evaluation, the final probability of a model is the mean of its 15 fold models under this rule |
| `post__rq3`, `post__xai` (final model specification) | cloud jobs of two development analyses: RQ3 (predictions under the expert mask, the automatic mask and single corrections, 94 eligible patients) and the region-token explanation (each region token replaced in turn by the learned absent-region token; exploratory) (`g12/post.py`) |
| `rq3rad`, `xaivol` (`lambda_stage6/mac/stage6_mac.py`) | radiomics checks of RQ3 (radiomics features of the RQ3 mask conditions), and the volumetric explanation (standardised coefficients of volumes + age) |
| addendum, `ADDENDUM_*`, `freeze_addendum.sh` | evaluation addendum (quality-control rule for failed automatic masks; second-stage models) |
| addendum to Gates 1 and 2, `addendum_gate12.py` | addendum on secondary comparisons and time-since-surgery strata |
| implementation addendum, implementation notes | implementation addendum and implementation notes of the final evaluation |
| operational specifications (and supplement) | operational specifications fixed before unblinding |
| `PREREGISTRATION*.md`, `prereg`, "pre-registered" (in file names, variables and comments) | the pre-specified protocol |
| `*_FROZEN_*.md`, `SHA256_*.txt` | freeze record and hash record of a protocol version |
| lock, `*_lock.json` | lock of a stage (SHA-256 of the protocol, code and inputs that the stage may use) |

## Final evaluation

| Internal name | Term in the paper |
|---|---|
| L1, `lambda_L1` | download and format check of the UCSD-PTGBM data on a cloud instance |
| L1R, `lambda_L1R` | lossless reorientation of the UCSD-PTGBM inputs |
| L2S, `lambda_L2S` | replacement of three superseded amendment input files on the shared cloud storage by their frozen versions (after the first stop of the integrity check) |
| L2, `lambda_final`, `final_*` | final evaluation |
| Phase A, `fin/`, `remote/run_final.sh`, `go_final.sh` | blinded inference (cloud; no IDH or molecular label available) |
| Phase B, `mac/phase_b.py`, `phaseb_lib.py` | unblinded analysis (local) |
| A0 (`fin/a0.py`, `fin/a0_rad.py`) | integrity check that each instance passed before reading any held-out or external file (six-step safety gate) |
| A1 (`fin/a1_masks.py`) | automatic masks of the final evaluation (Phase A step) |
| A2 (`fin/a2_infer.py`) | deep-model inference of the final evaluation (Phase A step) |
| A3 (`fin/a3_radiomics.py`) | radiomics and volumetric features of the final evaluation (Phase A step) |
| A4 (`mac/a4_record.py`) | record and checksum check of the Phase A outputs |
| `PHASE_B_STARTED`, `PHASE_B_RERUN_STARTED` | one-time markers of the unblinded analysis and of its single rerun |
| main, helper, `w1`, `w2`, `w3` | main instance and helper instances |
| copy kit, `lambda_copy_kit` | tool that copied the shared cloud storage to a local computer |
| backup kit, `lambda_backup` | tool that backed up the model checkpoints |
| `amel-filesystem` | the shared cloud storage volume of the study |
| rehearsal | full dry run on development data or synthetic stand-ins, before a freeze |

Note: the Phase A steps A1–A3 are unrelated to the ablations A1–A3 below.

## Models

| Internal name | Term in the paper |
|---|---|
| `armA` | RT-Transformer + age (the proposed model) |
| `imaging_only` | RT-Transformer, imaging only |
| `armB` | RT-Transformer + KL agreement |
| `armC` | RT-Transformer + SupCon |
| `armD` | InfoNCE variant |
| `robust` | segmentation-robust model |
| `resnet18` | 3D ResNet-18 |
| `multitask` | multi-task segmentation–genotype network |
| `region_token.py`, region-token model | RT-Transformer (region-token CNN–Transformer) |
| `radiomics+age__nested` | radiomics + age (nested) |
| `stable_radiomics+age__nested` | temporally stable radiomics + age |
| `volumetric+age__logreg` | volumes + age |
| `age_only` | age only |
| `E_model1`, `E_model2_primary`, `E_secondary_armA` (analysis E) | second-stage models: age and time since surgery, with or without an imaging score |
| `Kc_age`, `Kc_age_imaging` (analysis K-c) | second-stage models: age, with or without the imaging-only score |

## Post hoc architectural ablations

| Internal name | Term in the paper |
|---|---|
| A1, `abl1_no_region_tokens` | ablation A1: no region tokens (global average pooling) |
| A2, `abl2_no_absent_token` | ablation A2: no learned absent-region token |
| A3, `abl3_tokens_no_transformer`, `token_mixer: mean` | ablation A3: region tokens kept, Transformer replaced by a mean |
| `lambda_ablation_20261228` | dated code copy and launch kit of the ablations |

## Research questions and analyses

| Internal name | Term in the paper |
|---|---|
| primary endpoint, rows 1–3b | primary comparison: RT-Transformer + age vs radiomics + age on the held-out set |
| RQ1 | pre-operative (UCSF-PDGM) vs post-treatment (UCSF-ALPTDG) comparison |
| RQ2 | agreement between the two post-treatment examinations |
| RQ3, Section C | stability of predictions under automatic segmentation |
| Section D | single-error corrections (one missed small enhancing-tumour component restored, or one false component relabelled) |
| external check, `ucsd` | external evaluation on UCSD-PTGBM |
| strict clean set | strict clean subset (descriptive) |
| post hoc treatment strata | post hoc treatment-strata table (protocol deviation) |
| Appendix B | label provenance rules (measured or inferred IDH and 1p/19q) |
| `review_prep/` | post hoc checks for the revision of the paper |

## Masks, conditions and data

| Internal name | Term in the paper |
|---|---|
| `expert` | expert masks |
| `auto`, eligible-fold masks, `M2_f0` … `M2_f4` | out-of-fold automatic masks (the nnU-Net fold model that never saw the patient) |
| `M1` | five-fold ensemble mask, used when no fold model had seen the patient (all five fold models eligible; `g12.inputs.mask_source`). A patient seen by every fold model gets no automatic mask |
| `indep` | independent automatic masks (independent nnU-Net) |
| `relabelET`, `restoreET` conditions | single-error corrections (Section D) |
| `models/nnunet_v1` | nnU-Net segmentation models of the earlier study (five folds, BraTS 2024); only their plans and dataset description are included |
| `Paper 1`, `brats_pipeline`, `nnUNetTrainer_BratsV1`, `nnUNet-master` | the earlier segmentation study, its training code, its nnU-Net trainer and its own copy of nnU-Net v2 (none of them is in this repository; see [environment/README.md](../environment/README.md#independent-nnu-net)) |
| `LOCKED_heldout_*.parquet` ("LOCKED tables") | held-out radiomics, volumetric, age and strata tables, set aside by the radiomics feasibility analysis (`lambda_gate0/g0/tables.py`) and not read before the final stage |
| ALPTDG, `UCSF-ALPTDG` | UCSF-ALPTDG (development and held-out set) |
| PDGM, `UCSF-PDGM` | UCSF-PDGM (pre-operative cohort) |
| UCSD, `UCSD-PTGBM` | UCSD-PTGBM (external cohort) |
| `dev`, `heldout`, `alptdg_heldout` | development set, held-out set |
| `visit 1`, `visit 2` | first and second post-treatment examination |

## Names from the early design of the project

Some code comments and configuration files of `code/paper2_radiogenomics/` (mainly `src/radiogenomics/` and
`configs/`) date from before the protocol was written.

| Internal name | Meaning |
|---|---|
| "Method 4.1" … "Method 4.6" in code comments | sections 4.1-4.6 of an early draft of the manuscript: preprocessing, segmentation model and masks, region-token CNN–Transformer, losses, segmentation-robust training, implementation. They do not match the section numbers of the paper (Methods are Section 3) or of the protocol |
| B1, B2, B3, B4 | baselines of the early design: B1 volumetric features, B2 PyRadiomics features, B3 3D ResNet-18, B4 multi-task segmentation–genotype network |
| `configs/radiomics_params.yaml` (binWidth 0.1) | PyRadiomics settings of the early design (B2 in `src/radiogenomics/features.py`, local tests). The study's radiomics used `lambda_gate0/configs/radiomics_gate0.yaml` (binWidth 5) |
| `configs/model.yaml` | base settings of the deep models. Each stage's variants override some keys; for example, `lambda_gate12/configs/gate12.yaml` sets random initialisation (`encoder: random`) and the loss weights of each arm. The defaults in `model.yaml` (`encoder: nnunet`, `lambda_supcon: 0.5`, `lambda_agree: 0.1`) are not the settings of every final model |

## Folders

| Folder | Role |
|---|---|
| `code/paper2_radiogenomics/src/radiogenomics` | shared project package: preprocessing, crops, region tokens, models, losses, metrics |
| `code/paper2_radiogenomics/configs` | project configuration |
| `code/paper2_radiogenomics/lambda_*` | one kit per stage; `mac/` holds what ran on the local computer, `remote/` what ran on the cloud instance |
| `code/paper2_radiogenomics/scripts`, `laptop`, `lambda` | early set-up scripts of the project |
| `code/paper2_radiogenomics/tests` | local tests |
| `code/paper2_final_results`, `code/paper2_final_prelaunch`, `code/paper2_*_bundle` | analysis code and configurations that were run from those folders |
| `protocol/paper2_*` | frozen records, in the folder where each was frozen |
| `results/paper2_*` | aggregate result tables, in the folder where each was written |

The folder names start with `lambda_` because the GPU stages ran on rented cloud GPU instances.
