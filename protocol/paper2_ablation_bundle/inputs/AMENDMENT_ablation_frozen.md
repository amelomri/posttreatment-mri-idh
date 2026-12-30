# Amendment: architectural ablations A1, A2, A3 of RT-Transformer + age (development cohort only)

Dated amendment of 28 December 2026. Additional exploratory analyses; this amendment does not change the primary
analyses, the decision rules, the final model, the frozen thresholds or any frozen result.

## 1. Reason

The co-author review asked for architectural ablations of RT-Transformer + age (arm A of Gates 1-2). The protocol had
pre-specified two of them, without region tokens and without the absent-region token, and the supplement states that
they were not conducted. This amendment runs those two (A1, A2) and one more (A3), which keeps the region tokens but
replaces the Transformer with a mean, to separate the token representation from the attention model.

## 2. Variants

Each variant is arm A with exactly one change. Arm A itself is not retrained; its Gates 1-2 fits are the reference.

| variant | job name | change (configuration key) | what the model does |
|---|---|---|---|
| A1 | abl1_no_region_tokens | `model.region_tokens: false` | global average pooling of the CNN feature map, LayerNorm, age MLP, head (existing code path) |
| A2 | abl2_no_absent_token | `model.absent_token: false` | an absent region (fewer than 11 voxels) gives a zero vector instead of the learned absent-region token (existing code path) |
| A3 | abl3_tokens_no_transformer | `model.token_mixer: mean` | the six region tokens built exactly as in arm A (absent regions carry the absent-region token), their mean instead of [CLS] + Transformer, then LayerNorm, age MLP, head; no attention (`attn=None`) |

A3 is new code (11 lines in `src/radiogenomics/models/region_token.py` of the dated project copy, plus the default
`token_mixer: transformer` in `configs/model.yaml`; diff in `kit/A3_region_token.diff`). With the default
(`transformer`) the copy creates and initialises the parameters in the same order and gives bit-identical outputs to
the frozen arm A code for the same weights and input (check before launch).

Identical to arm A for every variant: development bundle (189 patients, 380 examinations; same SHA-256 as Gates 1-2);
5 outer folds of the frozen split v2; the same inner-validation patients (20% of each training fold, stratified by IDH,
seed 1000 + fold); seeds 0, 1, 2 (15 fits per variant, 45 in total); random initialisation of the encoder; expert masks
for training and evaluation; cross-entropy only (lambda_supcon = lambda_agree = 0, class weights of the training
fold); AdamW, learning rate 1e-4, weight decay 1e-4, cosine schedule with 5 warm-up epochs, 150 epochs, gradient
clipping 1.0; best epoch on the inner-validation IDH AUROC (every 5 epochs); batch 8 (IDH-balanced); bf16; the same
augmentation; crop and resize to 128^3; age input; 3-class head; P(IDH-mutant) = p1 + p2. Training code: the Gates 1-2
training code (via the amendment kit), one fit per GPU, `gpu_1x_a100_sxm4`.

## 3. Data and scope

Development cohort only (UCSF-ALPTDG development folds), patient-level out of fold. The held-out UCSF-ALPTDG patients,
PDGM and UCSD-PTGBM are not used: the bundle contains no held-out or external image, mask or label (the split file holds
the held-out identifiers only, so that every loader can refuse them). Reported as additional exploratory analyses.

## 4. Runs

Phase 1: 15 fits per variant. Each fit saves its own out-of-fold predictions (`oof_predictions.csv`, both
examinations of its outer fold); predictions are never saved only as a mean over seeds.

Phase 2: deterministic re-inference of the 15 fits of each variant, with the procedure of amendment B (float32, batch
size 1, deterministic algorithms, no autotuning; repeated pass on a sample to measure the numerical floor), each
patient scored by the fits of its own outer fold:
- pass "independent": expert masks and the independent nnU-Net masks with their single corrections, all development
  examinations (189 patients), as pass d;
- pass "eligible": expert masks of all development examinations and the out-of-fold Stage 4 masks with their single
  corrections (94 segmentation-eligible patients), as pass c.
One row per fit (variant, fold, seed); no mean over seeds is stored.

## 5. Analysis

Script `kit/mac/analyse_ablation.py` (Mac, saved predictions only). It first reproduces the Gates 1-2 report rows
(REPORT_GATE1.md), the development section C of the amendment report (REPORT_AMEND_DEV.md) and the development stability
rows of REVIEW_PREP_2.md, and stops on any difference.

5.1 Discrimination. Out-of-fold AUROC on the first post-treatment examination, mean probability over seeds 0-2, as
Table S3; 95% CI by patient-level bootstrap (2,000 resamples, stratified by IDH, seed 2026); paired difference model
minus arm A (same bootstrap) and DeLong p. Also reported, descriptively: AUROC per seed (the 5 fold models of a seed
pooled) and per fit (on its own outer fold).

5.2 Stability between expert and automatic masks, for both automatic sources, development, first examination, with
the measures of REVIEW_PREP_2.md section 3.3: mean |dp| (95% CI), median |dp|, median |dlogit| (p clipped to
[1e-6, 1 - 1e-6]), crossings split into corrections and new errors (exact McNemar), AUROC with expert and with automatic
masks and its change (paired bootstrap CI, DeLong), and paired differences vs arm A (AUROC loss with automatic masks;
mean |dp|; paired patient-level bootstrap, common patients). Thresholds: the frozen development rule (per outer fold,
Youden threshold of the expert-mask predictions of the other four folds, first examination), applied to the predictions
analysed. Reported for the mean over seeds and for the individual models: per seed (single-model predictions, the 5
fold models pooled) and per fit.

5.3 Side by side with arm A, RT-Transformer imaging only (Gates 1-2) and radiomics + age (nested; Gate 0), from their
existing saved predictions (not re-run).

5.4 Interpretation. Exploratory: no multiplicity correction, no claim of superiority or equivalence; estimates with
95% CIs; all results are reported whatever their direction. The results do not change the final model, any threshold
or any reported primary result.

## 6. Safeguards

The code, this amendment (frozen copy) and the inputs are hashed into `ablation_lock.json`; every training and
re-inference job verifies the lock and refuses to start on any difference. Each instance first runs a rehearsal
(one fit of 2 epochs on the real data and both re-inference passes on 3 patients) and starts the full queue only if
it passes. The run never terminates an instance: the results are copied to the Mac and their SHA-256 verified before
the instance is terminated. No API key, SSH key or token is stored in any file. Any deviation is recorded in a dated
note.

## 7. Approval

Approved by: Pr. Giansalvo Cirrincione on 28 December 2026 (reference: email of 28 December 2026)

This file is frozen (read-only copy `AMENDMENT_ablation_frozen.md` in the bundle) and its SHA-256 is written into
`ablation_lock.json` before any launch.
