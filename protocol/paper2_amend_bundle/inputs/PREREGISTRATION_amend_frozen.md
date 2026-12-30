<!-- Addendum freeze: 2026-12-07 10:06:16 CET; addendum SHA-256 53a1d9cf24242b904d4429d8b7fbed7f25c20947a7c9fdead2385ca9539db649; code SHA-256 085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488 (amendment code, unchanged; g12.common.code_sha256); split v2 70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2 -->
# Fixed before any training (fill in, date, and do not change afterwards)

Date fixed: 2026-11-30 00:11 CET (Gate 0, protocol v6; frozen dated read-only copy in preregistration_frozen/, SHA-256 in the lock file)
Revision: 2026-11-26, after the supervisor's review (binary IDH primary, age baselines, treatment variables never as
inputs, SupCon loss, 5-fold gates with CIs, Gate 0 on the laptop). Nothing has been trained or evaluated before it.

## Endpoints
- **Primary:** AUC of binary IDH (IDH-mutant vs IDH-wildtype; p = p1 + p2) on the UCSF-ALPTDG held-out scans
  (post-treatment), expert masks, setting E2. Patient-level bootstrap 95% CI (2000 resamples). Proposed model = mean of
  the five fold models' probabilities (mean over seeds 0-2 when reported as the final number).
- **Secondary:** macro-AUC (one-vs-rest) of the 3-class WHO 2021 subtype (IDH-wildtype / IDH-mutant 1p/19q-intact /
  IDH-mutant 1p/19q-codeleted) on the same scans.
- **Exploratory:** pre-operative 1p/19q (codeleted vs intact within IDH-mutant, UCSF-PDGM, 13 codeleted patients);
  UCSD-PTGBM (E7): binary IDH only, used once at the very end, for specificity and calibration (12-13 IDH-mutant
  patients).

## Primary comparisons (Holm-corrected, primary endpoint)
1. Proposed vs **age + radiomics**: PyRadiomics features + age, L1 logistic regression, binary IDH
   (`B_pyradiomics_expert+age_l1_logreg__idh`; fixed here, not chosen as the best of several models).
2. Proposed vs the multi-task deep baseline **B4**.
All other results are secondary and descriptive.

## Baselines
- Age only: logistic regression on age at the scan (`B_age_logreg__idh`).
- B1 volumetric + logistic regression; B2 PyRadiomics + L1 logistic regression / Random Forest / XGBoost / TabPFN;
  each with and without age; both tasks (binary IDH, 3-class). Hyperparameters by inner patient-grouped CV.
- B3 (3D ResNet-18) and B4 (multi-task U-Net): deep baselines; they get the same age input as the proposed model and
  B4 the same nnU-Net fold-0 initialisation (B3 random).
- E5: cohort-only floor (class frequencies of the scan's cohort) next to the pooled AUC (cohort shortcut).

## Clinical variables
- **Age at the scan is the only clinical model input** (age-only, age + radiomics, and the deep models' age input:
  scaled age + missing flag added before the head; configs/model.yaml `age_input`).
- **Treatment variables are never model inputs**: time since surgery, radiotherapy, chemotherapy, treatment at the
  scan, number of surgeries, extent of resection, survival, MGMT, grade, diagnosis text. Treatment is chosen according
  to the genotype and would leak the label. They are used only for stratified results and sensitivity analyses
  (IDH AUC within strata: time since surgery below / above the median, radiotherapy before the scan yes / no,
  chemotherapy before the scan yes / no, on treatment at the scan). classical.py refuses them as features
  (clinical.py FORBIDDEN_INPUTS).

## Proposed model (configs/model.yaml as of the date above)
- Region-token CNN-Transformer on the nnU-Net encoder (fold-0 weights), age input.
- **Encoder initialisation fixed (2026-11-27, before any result): the fold 0 nnU-Net model** (the development fold;
  B4 uses the same fold 0 initialisation). Encoder-eligible patients = the fold 0 model was trained on none of their
  scans (any time point of their BraTS patient); counted in Appendix B.
- Loss: class-weighted partial-label cross-entropy (3 classes) + lambda_s x **supervised contrastive loss on the
  binary IDH label** (temperature 0.1; positives = all other scans in the batch with the same IDH status) + lambda_a x
  same-patient prediction agreement (symmetric KL between two scans of one patient). The earlier patient-level InfoNCE
  is removed. lambda_s = 0.5, lambda_a = 0.1; they may be tuned on the validation folds only (lambda_s in
  {0, 0.25, 0.5, 1}, lambda_a in {0, 0.1, 0.3}).
- **Class-balanced batches:** IDH-wildtype and IDH-mutant scans in about equal numbers per batch (the smaller group
  oversampled), both scans of a patient in the same batch (data.BalancedPairSampler).
- Best epoch: highest validation **IDH AUC** within each training fold, on the setting's validation cohort.
- Ablations: **no SupCon loss** (abl3), **no agreement loss** (abl4), **random initialisation** (abl6, mandatory,
  3 seeds), no region tokens, no absent token, expert masks only, no age input (image only).
- Seeds 0, 1, 2 where results are compared (scripts/grid.txt); mean +- SD over seeds reported.

## Label rules
- Genotype from the integrated WHO 2021 diagnosis first, the separate IDH / 1p/19q fields otherwise (labels.py).
- IDH unknown and 1p/19q codeleted -> IDH-mutant, codeleted (WHO 2021: whole-arm 1p/19q codeletion defines
  oligodendroglioma, IDH-mutant). Concerns 5 UCSF-ALPTDG patients.
- One patient = all scans linked through the mapping sheet (chains merged: PID0202 + PID0203 -> PID1570, confirmed
  independently: both are BraTS patient PID0301, 4 time points; PID0015 -> PID1614 + PID1877) and all
  suspected duplicates (below). The genotype must agree over the patient's scans.
- Partially labelled patients (IDH-mutant, 1p/19q unknown): IDH-mutant for the primary endpoint and in training;
  partial-label loss for the 3-class head; not in the 3-class metrics. MGMT: not used.

## Exclusions
- Patients without IDH status (59 UCSF-ALPTDG patients on the real tables, 2026-11-26).
- Patients with conflicting genotype between scans (1: PID1597 astrocytoma vs PID0223 oligodendroglioma).
- Scans failing preprocessing (work/cache/preprocess_log.csv), reported in the patient flow diagram.

## Duplicate patients (audit.py dups and brats_overlap.py, before the split)
- Clinical rule, calibrated on the linked pairs (all 30 linked pairs with survival data pass): same sex, same age at
  diagnosis (+-1.5 y), genotype not conflicting, both deceased with the same survival from the first surgery
  (+-7 days); then the lesion position (expert-mask centroid in the brain box) within the 90th percentile of the
  linked pairs (laptop, with the images). Real tables: 23 unlinked clinical candidates (strongest: ALPTDG PID0038 /
  PID1808; ALPTDG PID0098 / PID0099). Pairs not excluded by the image check are kept in one fold
  (work/suspected_links.csv); they are not counted as paired patients (E3).
- Two project patients matched to the same BraTS 2024 patient are one person (found: PID0202 / PID0203, already linked).

## Held-out set and folds
- `work/splits.json` written by `python -m radiogenomics.splits` (seed 2026, 20% of patients, stratified by subtype,
  cohort group and paired status), on the laptop (STAGE=split), and reused unchanged on Lambda.
  SHA-256 of splits.json (final, v2 (after the duplicate check)): 70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2
- Checked by `python -m radiogenomics.audit splits`: zero patients shared between any two of fold0-4 / heldout (by
  unified ID, by raw cohort key, by linked and suspected pair).
- Expected counts (real tables, 2026-11-26, the 23 clinical candidates merged; final after the image check):
  UCSF-ALPTDG per CV fold 17-18 IDH-wildtype / 20-21 IDH-mutant (9-11 intact, 9-10 codeleted, 1 partial); held out
  22 wildtype / 24 mutant (11 intact, 12 codeleted, 1 partial). UCSF-PDGM per fold 60-61 wildtype / 16-17 mutant
  (2 codeleted); held out 77 / 21 (3 codeleted). 58 linked (paired) patients (53 wildtype, 5 IDH-mutant intact), 12
  held out. Per-fold AUCs are unstable: the pooled out-of-fold AUC with its CI is reported.
- Number of held-out patients: 133 (of which PDGM+ALPTDG paired: 12)
- The held-out set is LOCKED (io_utils.require_heldout_unlocked) until all choices are fixed; only
  scripts/09_predict_evaluate.sh opens it, once; every access is logged in work/heldout_access.log.

## nnU-Net masks: patient-level provenance (RQ3, after Gate 0, on Lambda)
- The five segmentation fold models were trained on 1080 BraTS 2024 cases split by case, not by patient. A fold is
  clean for a patient if none of the patient's BraTS cases is in its training list; the OOF mask is that of a clean
  fold (M1 if no fold saw the patient).
- Real data (2026-11-27, Appendix B verification): every UCSF-ALPTDG expert mask was compared (Dice) with all 1350
  BraTS 2024 training labels and the 271 additional cases, after an exact voxel mapping between the two grids. All
  596 scans are BraTS 2024 training cases (592 voxel-identical, 4 Dice >= 0.9999; best match of another BraTS patient
  <= 0.71; threshold 0.99); 468 are in the 1080-case CV pool. Exposure counted per BraTS patient (all its time points).
  UCSF-ALPTDG: **13 strict clean** patients (6 IDH-mutant, 3 wildtype, 4 no IDH); of the 235 with IDH status, 121
  segmentation-eligible and 30 encoder-eligible (fold 0). UCSD-PTGBM (official BraTS IDs): of 123 patients with IDH
  status, 113 segmentation-eligible, 74 strict clean, 81 encoder-eligible. (The 2026-11-26 volume-only matching missed
  4 near-identical scans and over-counted the strict clean set as 15.)
- RQ3 (radiomics and deep models on automatic vs expert masks) is reported on the clean patients, and on clean +
  unverified as a sensitivity analysis. It is **not part of Gate 0**: it needs the nnU-Net masks (Lambda).

## Gate 0 as implemented for protocol v5 (lambda_gate0/, written 2026-11-28, before any extraction)
- **Radiomics settings** (`lambda_gate0/configs/radiomics_gate0.yaml`; hash stored in every feature table):
  - images and masks re-oriented to LPS and resampled to 1 mm isotropic (images B-spline, masks nearest neighbour);
  - intensity normalisation with the PyRadiomics formula, (x - mean) / SD x 100, computed over the brain voxels
    (brain mask; PDGM: provider's brain segmentation, ALPTDG: non-zero voxels, holes filled);
  - fixed bin width 5 on that scale; voxel array shift 300; original images only (no wavelet, no LoG);
  - feature classes: shape (once per region), first order, GLCM, GLRLM, GLSZM, GLDM, NGTDM (PyRadiomics 3.1.0).
  - Regions: enhancing tumour, necrosis, oedema, resection cavity (post-treatment only), 5 mm peritumoural ring
    (inside the brain), whole lesion. Sequences: T1, T1c, T2, FLAIR, max(T1c - T1, 0) (on the brain-z-scored
    images). A region with fewer than 11 voxels gets missing values plus a "region absent" indicator.
- **Gate 0 code** (`lambda_gate0/configs/gate0.yaml`, `g0/gate0.py`):
  - binary IDH on the first post-treatment examination, ALPTDG development folds (189 patients); out-of-fold
    predictions pooled over the 5 folds;
  - models: age only; radiomics, radiomics + age, temporally stable radiomics (ICC(2,1) > 0.5 between the two visits,
    estimated on the training-fold ALPTDG patients only) with and without age, each with L1 logistic regression,
    random forest, XGBoost and TabPFN; B1 volumetric with and without age;
  - all imputation, scaling, selection and tuning inside the training folds;
  - patient-level bootstrap (2000) and DeLong p for the difference with age only.
  - **Pass rule unchanged:** radiomics + age (L1 logistic regression) vs age only, 95% CI of the AUROC difference
    above 0.
  - RQ1: the same models on the PDGM development folds; difference PDGM - ALPTDG with a joint patient bootstrap;
    the verified pairs descriptively.
  - Sensitivity: measured labels only (refit); time-since-surgery strata (descriptive).
  - The code was first run only on 3 permutations of the labels. The true-label run is refused unless this file
    holds the split SHA-256 and the date above.
- **Suspected duplicates** (`lambda_gate0/configs/dupcheck.yaml`), decided before Gate 0:
  - Score: correlation of the T1c intensities inside the brain after registration (none / rigid / affine), calibrated
    on same-patient pairs (ALPTDG time 1 vs time 2, PDGM follow-up scans, the 58 verified pairs) and on random
    different-patient pairs.
  - Confirmed if above every different-patient pair; rejected if within the different-patient range and below the
    same-patient range; otherwise kept merged.
  - A rejected merge splits the patient; each part keeps the partition of the merged patient. The new split
    SHA-256 and every change are recorded.
- **Superseded by protocol v6 (next section):** the Gate 0 model (one nested pipeline instead of a fixed L1 logistic
  regression), the model list and the criterion wording. The radiomics settings above stay, with minimumROISize 10.

## Gate 0 criteria, protocol v6 (approved; written 2026-11-29, before the feature extraction and any true-label analysis)
Fixed: 2026-11-30 00:11 CET. Final split SHA-256: `70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2`. No git: at the freeze
(`lambda_gate0/mac/4_prereg_freeze.sh`) a dated, read-only copy of this file and a code snapshot are saved in
`preregistration_frozen/`, and their SHA-256, the date and time, and the SHA-256 of the Gate 0 code, the split and the
feature tables are recorded in the lock file; nothing is pushed anywhere; `g0/gate0.py --mode true` refuses to run if any of them differs. No criterion, model or
setting is changed after this point.

- **Never used in Gate 0** (no training, preprocessing fit, feature selection, tuning, threshold, prediction or
  metric): the ALPTDG
  held-out set (46 patients), the 12 verified pre/post pairs in it, every PDGM patient linked to a held-out ALPTDG
  patient, the PDGM held-out set, UCSD-PTGBM. Gate 0 reads only the development tables (`*_dev.parquet`); a leak check
  refuses any held-out or excluded patient in them.
- **Not run now:** nnU-Net retraining, extra cohorts, net reclassification, decision-curve analysis (counts only for
  an independent segmentation model and the external cohorts, without training).
- **Data rules (protocol v6, Section 4):** PID1440 (IDH inferred) excluded from the external estimates;
  PID1390_01, dated on the day of surgery: its BraTS 2024 expert annotation contains a resection cavity
  (5299 voxels), so it was acquired after the resection and is kept as the first post-treatment examination;
  PID1533 stays inferred (1p/19q "relative co-deletion", no original report).
- **Final split** (patient-level, stratified by IDH; suspected merges confirmed or rejected by image comparison before
  freezing; a rejected merge becomes separate patients that keep their partition): ALPTDG PID0063 / PID0138 rejected (S = 0.170); PID0098 / PID0099 confirmed (S = 0.629). PDGM-PDGM links of the 11 groups (11): 10 rejected, 1 LINKED (conservative). PDGM-ALPTDG clinical candidates (10): 7 uncertain, kept linked, 3 confirmed. Split v2 (after the duplicate check); details in the run's reports/03_duplicates.md and duplicates/pairs.csv.
  Counts on the final split: ALPTDG with documented IDH 235 (126 / 109): development 189 (102 / 87), held-out 46 (24 / 22); PDGM 489 (102 / 387) (development 389 / held-out 100); verified pre/post pairs 58 (held-out 12 (never used before stage 6)); UCSD-PTGBM external 122 (12 / 110); RQ3 combined 233 (ALPTDG 121 + UCSD 112 (UCSD excluded: PID1440)). IDH-mutant / IDH-wildtype; source: appendix_b_A1_A10_v6.csv.
- **Primary comparison:** binary IDH (documented), first post-treatment examination, ALPTDG development folds
  (189 patients, 102 IDH-mutant / 87 IDH-wildtype), expert masks, out-of-fold predictions pooled over the 5 folds.
  - Age only: logistic regression on age at the examination (C by inner cross-validation).
  - Radiomics plus age: **one nested pipeline** that chooses the classifier (L1 logistic regression, random forest,
    XGBoost or TabPFN), the features (univariate selection, after imputation, near-constant and |r| > 0.95 removal,
    scaling) and the hyperparameters by inner 3-fold stratified cross-validation within the training folds only
    (highest mean inner AUROC), then refits the chosen pipeline on the training folds. The best classifier is never
    picked afterwards from the out-of-fold results.
  - **Criterion: met if the 95% patient-level bootstrap CI (2000 resamples) of the paired AUROC difference (radiomics
    plus age minus age only) is above zero.** If not met: "criterion not met; review with the supervisors" (no
    termination).
- **Also reported with 95% CIs:** radiomics only (same nested pipeline); each classifier separately with age
  (descriptive); volumetric features plus age (logistic regression); temporally stable radiomics (ICC(2,1) > 0.5
  between the two post-treatment visits, computed within the training folds of each outer fold) plus age (nested).
  DeLong p for each paired difference with age only.
- **Separation rule:** for each outer evaluation fold, every step fitted from data is fitted only on the other four
  folds: imputation, feature scaling, removal of near-constant and correlated features, feature selection,
  hyperparameter tuning, classifier choice, the temporally stable feature set and the decision threshold. Intensity
  normalisation is per examination (its own brain voxels; no parameter estimated across patients) and the bin width
  is fixed. Automatic checks: every fit records the patients it was fitted on and the run stops if one belongs to its
  outer fold; the self-test verifies that the fingerprint of every fitted object of an outer fold (outer model, inner
  threshold models, nested selection) is unchanged when that fold's features and labels are replaced.
- **Thresholds:** the threshold of outer fold k is the Youden threshold of predictions produced by an inner
  cross-validation run entirely within the other four folds (each inner model, fitted on three of them with the same
  pipeline, predicts the fourth); the original five-fold out-of-fold predictions are never reused for this.
  Sensitivity and specificity with 95% CIs are reported for age only and the primary model. The final-test threshold
  (stage 6) is the Youden threshold of the pooled out-of-fold development predictions, recorded and frozen.
- **Encoder-eligible development patients:** out-of-fold predictions only, reported descriptively.
- **RQ1:** PDGM development folds only (every PDGM patient linked to a held-out ALPTDG patient excluded): age only
  and radiomics plus age (same nested pipeline), AUROC with CI; the difference with ALPTDG is descriptive, because
  the cross-cohort comparison cannot isolate the effect of treatment. Development pre/post pairs only (never the 12
  held-out pairs): out-of-fold probabilities of the post-treatment classifier (the ALPTDG fold model that excluded the
  patient) applied to both examinations, with the cavity features marked absent on the pre-operative examination;
  a PDGM-trained classifier applied to both examinations as sensitivity analysis. Descriptive only.
- **Exploratory, after the primary analysis:** 1p/19q codeletion (codeleted vs intact) within the IDH-mutant ALPTDG
  development patients with known 1p/19q, first examination, same nested pipeline (and age only), AUROC with CI;
  measured and inferred labels reported separately (number of patients and mean predicted probability per label and
  provenance; all inferred labels are intact); measured-labels-only refit as sensitivity analysis.
- **Sensitivity:** measured IDH labels only (age only and the primary model refitted without the inferred IDH labels);
  stratification by time since surgery (median split; descriptive; never a model input).
- **Report (Report 2):** one table of all AUROCs and differences with patient-level 95% CIs, the criterion result in
  one sentence, the run date and time, and all hashes. Report 1 (duplicate check, final split hash, leak check,
  counts per cohort and partition, UCSD-PTGBM available vs final population) is sent before any Gate 0 result.
- **Software and settings:** Python 3.10, scikit-learn 1.5.2, XGBoost 2.1.4, TabPFN 2.0.9 on the CPU, PyRadiomics
  3.1.0 (commit 6a761c4), seed 0; the code was first run on 3 permutations of the IDH labels (every AUROC near 0.5)
  on Lambda; the true-label run (Part B) runs once, on the Mac, with the same code and environment versions.
- **Radiomics settings:** as in the section above, with PyRadiomics minimumROISize 10 (regions of 11 voxels or more
  are analysed; fewer than 11: absent); a region rejected by PyRadiomics' own checks (e.g. a single-slice region) is
  treated as absent and listed in the extraction report.

## Amendment before use of true labels (2026-11-29 20:58 CET)
Written after the Lambda Part A run gate0v6_20261129_1213 and before any use of the true IDH labels (no model has
been fitted on them). Both changes are recorded with their rationale in `DECISIONS_LOG.md`; they replace the
corresponding rules above where they differ.

1. **Duplicate pair PID1534 / PID1948: LINKED (conservative).** The pre-specified rule gave "uncertain" (S = 0.596;
   PDGM-PDGM different-patient pairs: 99th percentile 0.572, maximum 0.612; same-patient pairs from 0.700). Both
   identifiers stay one patient (PID0930) in the same partition and the same cross-validation fold (fold 4); split v2 is
   unchanged. Rationale: S lies in the grey zone (0.572 < S <= 0.612). The other evidence (lesion Dice 0, lesion
   centres 72 mm apart) suggests different patients, but linking cannot cause leakage and avoids changing the rule
   after seeing the score. The Part A check counts an uncertain target resolved by documented conservative linking
   (`lambda_gate0/configs/duplicate_resolutions.yaml`) as decided.
2. **Shuffled-label check: one-sided (the direction of leakage).** The check fails only if any shuffled AUROC > 0.65
   or the mean shuffled AUROC across models and permutations > 0.55 (this replaces "every AUROC within 0.35-0.65" and
   the limit on CIs above 0.5, which is now reported only). All values are reported, including the random forest,
   permutation 3 = 0.329. Cross-validated AUROC on shuffled labels is known to be biased slightly below 0.5, so a low
   value is not evidence of leakage. Extra check: 20 more shuffled-label permutations of the random forest only (same
   patient-level folds, no true labels), reported as minimum, 5th percentile, mean and maximum, with the position of
   0.329; any of them above 0.65 also fails the check.
3. **TabPFN kept; self-test and shuffled runs repeated on the Mac.** TabPFN could not be loaded in the Lambda
   environment (an old system package there uses the removed `np.int`), so the Lambda self-test and the 3 shuffled
   runs used the nested pipeline without TabPFN (L1 logistic regression, random forest, XGBoost) and had no TabPFN
   model. The nested pipeline stays as preregistered (with TabPFN). Before the true-label run, the self-test and the 3
   shuffled permutations are repeated on the Mac with TabPFN (same copied features, final split and code; TabPFN
   required, the run stops if it cannot load); these Mac runs, with the rule of item 2, decide the shuffled-label
   check, and the Lambda runs are reported alongside. The true-label run uses the same Mac environment (TabPFN 2.0.9
   on the CPU). Decision: investigator, 2026-11-29, before any true-label analysis.

## Gate 1 and Gate 2 rules (protocol v6, approved; fixed with the Gate 0 criteria above)
- **Gate 1** (proposed model, random initialisation, vs the best radiomics plus age; pooled out-of-fold predictions of
  the five development folds). The 0.05 margin is a provisional resource-allocation rule, not clinical
  non-inferiority. **Continue** if the lower 95% CI bound of the AUROC difference (proposed minus best radiomics plus
  age) is above -0.05; **evidence of deterioration** if the upper bound is below 0; otherwise **inconclusive**.
- **Gate 2** (longitudinal arms B and C vs arm A; five development folds). Main agreement measure: intraclass
  correlation of the predicted probabilities between the two post-treatment visits (higher is better). An arm (B or C)
  is **extended** if the ICC difference versus arm A has a 95% CI above 0 and the AUROC difference versus arm A has a
  lower 95% CI bound above -0.03; **evidence of deterioration** if either upper bound is below 0; otherwise
  **inconclusive**. Arms A, B and C use the same seed budget; any extra run is labelled a follow-up experiment.
- These rules replace the Phase 1 Gate 1 and Gate 2 criteria in the table below (written before protocol v6).

## Gates 1 and 2 (Stage 4, Gate 1, Gate 2; written 2026-11-30 before any deep-model training or result)
Frozen as a dated read-only copy with the SHA-256 of the exact code that runs (lambda_gate12; header line of the
frozen copy). This section details and, where it differs, replaces the "Gate 1 and Gate 2 rules" above. Run: one A100,
detached (lambda_gate12/README.md); configuration lambda_gate12/configs/gate12.yaml (hashed into the code SHA-256).
- **Data.** UCSF-ALPTDG development folds only: 189 patients (102 IDH-mutant / 87 IDH-wildtype), 380 post-treatment
  examinations (PID0795 has two ALPTDG identifiers, PID0202 and PID0203, both linked to PID1570; all four examinations
  are used in training). Frozen split v2 (SHA-256 70c678c8...). Held-out patients (ALPTDG held-out, PDGM held-out,
  PDGM linked to held-out ALPTDG), PDGM and UCSD-PTGBM: no image, mask or label is uploaded or processed. Expert
  masks; preprocessing as Gate 0 (radiogenomics.preprocess, expert masks).
- **Visits.** Visit 1 = the first post-treatment examination used in Gate 0; visit 2 = the other examination of the
  same ALPTDG identifier. AUROCs use visit 1; agreement uses visits 1 and 2 (189 patients).
- **Proposed model (Gate 1) = arm A (Gate 2).** Region-token CNN-Transformer (configs/model.yaml: architecture, AdamW
  lr 1e-4, weight decay 1e-4, cosine schedule with 5 warm-up epochs, 150 epochs, batch 8 with IDH-balanced batches
  and both examinations of a patient in the same batch, bf16, gradient clipping 1.0, augmentation as configured),
  **random initialisation**, expert masks for training and evaluation, age input, supervised cross-entropy only.
  5 outer folds x 3 seeds (0, 1, 2). No hyperparameter tuning.
- **Separation rule (deep models).** For outer fold k, training uses the other four folds only. **Best epoch: highest
  IDH AUROC on an inner validation set = 20% of the outer fold's training patients (stratified by IDH; the same
  patients for every variant and seed of that fold); the model is trained on the other 80%** (decision of the
  investigator, 2026-11-30). The outer fold is predicted once, after training, by the best-epoch checkpoint; no
  outer-fold label is read before. Every fit records its training, inner-validation and outer patient sets; any
  overlap is a fatal failure.
- **Gate 1 comparison.** Proposed (arm A) vs the nested radiomics plus age pipeline of Gate 0 (its out-of-fold
  predictions reused; AUROC 0.876). Pooled out-of-fold predictions of the five development folds, visit 1; **the
  decision uses, per patient, the mean probability of the three seeds** (decision of the investigator, 2026-11-30);
  each seed is reported. Paired patient-level bootstrap (2000 resamples, stratified by IDH) 95% CI of the AUROC
  difference (proposed minus comparator) and DeLong test.
- **Gate 1 decision** (0.05 = PROVISIONAL RESOURCE-ALLOCATION MARGIN, not clinical non-inferiority): **continue** if
  the lower CI bound of the difference is above -0.05; **evidence of deterioration** if the upper bound is below 0 and
  the lower bound is at or below -0.05; otherwise **inconclusive**. If not "continue": review with the supervisors;
  RQ1 and RQ3 focus on the radiomics models.
- **Additional pre-specified comparisons (reported, not decision criteria),** each as AUROC with CI and the
  difference with arm A (CI, DeLong): volumetric plus age (0.914), temporally stable radiomics plus age (0.901), age
  only (Gate 0 out-of-fold predictions); deep comparators of protocol v6, all random initialisation, expert masks,
  5 folds x 3 seeds, same training settings: **3D ResNet-18** from scratch (MONAI; 5 channels + whole-lesion mask;
  age input); **imaging only** = arm A without the age input; **imaging plus age** = arm A itself (not trained again)
  (decision of the investigator, 2026-11-30); **multi-task segmentation-genotype model** (nnU-Net U-Net with a
  bottleneck Transformer and a genotype head; genotype cross-entropy + segmentation cross-entropy and Dice against the
  expert mask), **random initialisation** (decision of the investigator, 2026-11-30; replaces the fold 0 nnU-Net
  initialisation written on 26 November).
- **Gate 2 arms** (protocol v6, Section 6.2), same patients, examinations, folds, epochs, batch size and seeds:
  A = supervised cross-entropy only (the Gate 1 runs, not repeated); B = A + agreement between the predictions for
  the two examinations of a patient (symmetric KL, weight 0.1); C = B + supervised contrastive loss on the IDH label
  (weight 0.5, temperature 0.1); D = patient-level InfoNCE of version 1 (positives = the other examination of the same
  patient; weight 0.5, temperature 0.1), 1 seed, descriptive. A, B, C: 3 seeds.
- **Gate 2 measures.** Main: ICC(2,1) (two-way random effects, absolute agreement, single measurement) of the
  predicted probabilities of IDH-mutant between visits 1 and 2 (out-of-fold, mean over seeds), 95% CI of the
  difference vs arm A; AUROC difference vs arm A (visit 1). Also reported: mean absolute difference of the
  probabilities and Cohen's kappa at the decision threshold (per outer fold: the Youden threshold of that fold's
  inner-validation predictions, visit 1, mean over seeds). Paired patient-level bootstrap (2000, stratified by IDH).
- **Gate 2 decision** (0.03 = PROVISIONAL RESOURCE-ALLOCATION MARGIN): **extend** an arm only if the ICC difference has
  a 95% CI above 0 and the AUROC difference a lower bound above -0.03; **evidence of deterioration** if the ICC
  difference has an upper bound below 0, or the AUROC difference an upper bound below 0 and a lower bound at or
  below -0.03; otherwise **inconclusive**. Extra runs are labelled follow-up experiments.
- **Stage 4 check (before any true-label training).** Arm A on outer folds 0 and 1, seed 0, **shuffled labels**
  (patient-level permutation of the development labels, seed 4242): pooled out-of-fold AUROC (visit 1) <= 0.65 and the
  separation audit passed; otherwise the run stops (fatal). Runtime per fold reported.
- **Automatic masks (Stage 4, descriptive; for RQ3 later).** The 94 segmentation-eligible development patients (both
  examinations) receive a mask from one fold model that never saw any of their examinations (the first clean fold;
  the five-fold ensemble if no fold saw the patient), no mirroring; checked for labels, empty masks and volumes.
  They are not used by any Gate 1 or Gate 2 model.
- **Limits.** 36 h of instance time or $100, whichever first; if a mid-run estimate exceeds them, the pending runs of
  the multi-task model, then of arm D, are not started, and this is reported. (Replaced by the amendment below.)

## Amendment before the launch of Gates 1 and 2 (2026-11-30, written before any deep-model training or result)
Instruction of the investigator, 2026-11-30, after the first freeze of 09:04 CET (frozen copy
PREREGISTRATION_gates12_20261130_090405.md, SHA-256 906dbc9f...) and before any launch:
1. **No run is dropped.** The multi-task model and arm D keep all their seeds (5 folds x 3 seeds and 5 folds x 1 seed);
   the rule of the "Limits" item above (dropping the pending multi-task runs, then arm D) is removed. 36 h was a target,
   not a cut.
2. **Safety limits only: 48 h of instance time or $110**, whichever first. They exist only to stop a stuck run; at the
   limit everything is saved and the instance terminates (unfinished runs keep their checkpoints).
3. **End of the run:** as soon as all jobs are finished and REPORT_STAGE4, REPORT_GATE1 and REPORT_GATE2 are written,
   the final copy to amel-filesystem is made, the checksums verified, and the instance terminates at once.
   **Stuck run:** no job progress and the GPU idle for 60 minutes: everything is saved, FAILURE.md written, and the
   instance terminates. Fatal failures (Stage 4 failed, separation violation, missing input, lock mismatch, broken
   environment) are unchanged.
4. **Instance:** gpu_1x_a100_sxm4 (one A100 SXM4, 40 GB) in us-east-1 only, at most $1.99/h, with amel-filesystem.
5. No change to any model, data, split, criterion, threshold or analysis. The four decisions of the investigator above
   (imaging only = arm A without the age input; best epoch on the 20% inner validation split; multi-task model with
   random initialisation; Gate 1 / Gate 2 decisions on the mean probability over seeds 0-2) are unchanged.
6. Implementation only (no effect on any result): the number of parallel jobs comes from the GPU memory calibration on
   the A100 at the start; evaluations run on the CPU while the GPU queue continues; results are also copied to the
   investigator's Mac every 30 minutes while it is awake.

## Addendum to Gates 1 and 2: secondary comparisons and strata (2026-12-01, written before any Gate 1 result)
Instruction of the investigator, 2026-12-01. Written while arm A was still training (7 of 15 arm A runs finished),
before REPORT_GATE1.md had been computed. The status outputs seen until then showed run progress only (epochs,
runtimes, memory), no arm A performance. **The Gate 1 and Gate 2 decision rules above are unchanged; nothing in this
addendum is a decision criterion.** All items use the same data as Gate 1: pooled out-of-fold predictions, first
post-treatment examination, arm A = mean probability over seeds 0-2, Gate 0 out-of-fold predictions for the
radiomics and volumetric models, paired patient-level bootstrap (2000 resamples, stratified by IDH, seed as in
Gate 1) for 95% CIs, and DeLong p-values.
1. **Arm A vs nested radiomics plus age** (radiomics+age__nested) and **arm A vs volumetric plus age**
   (volumetric+age__logreg): AUROC of each, and the paired AUROC difference (arm A minus comparator) with 95% CI and
   DeLong p. (Both are already listed above; restated here so that the addendum report is complete.)
2. **Volumetric plus age vs nested radiomics plus age:** paired AUROC difference (volumetric minus radiomics) with
   95% CI and DeLong p, on the same patients.
3. **Time-since-surgery strata** (descriptive): time from the first surgery or diagnosis to the first post-treatment
   examination, at or below vs above the median of the development patients (730 days, the same split as Gate 0,
   REPORT_2). Within each stratum: AUROC with 95% CI (bootstrap stratified by IDH within the stratum) of arm A,
   radiomics+age__nested and volumetric+age__logreg, and the paired differences arm A minus each comparator. For
   Gate 2: ICC(2,1) between the two post-treatment examinations of arms A, B and C within each stratum, with 95% CI.
   Time since surgery is used only to form the strata, never as a model input (clinical variables rule above).
4. **Where:** computed on the investigator's Mac from the out-of-fold predictions and the clinical table
   (REPORT_ADDENDUM.md); the clinical treatment variables are not uploaded to the training instances.
5. **Runs on several instances:** if the same run (variant x fold x seed) is completed on two instances, the result
   that finished first is used; the other is kept and listed in the reports. Training, data, split, folds, seeds and
   model settings are identical on every instance (same frozen code, lock and inputs).

## Final stage (stage 6): development part and conditional items (2026-12-02, written before any stage-6 run)
Instruction of the investigator, 2026-12-02, after Gate 1 (CONTINUE: arm A minus radiomics+age__nested 0.019, 95% CI
-0.012 to 0.048) and Gate 2 (arms B and C INCONCLUSIVE: no extension). Written before any stage-6 training or analysis
and before any access to the held-out set. Kit lambda_stage6 (configs/stage6.yaml, hashed into the lock). The Gate 0,
Gate 1 and Gate 2 rules and results above are unchanged.

**A. Fixed now for the held-out evaluation (run only after the supervisors confirm; the held-out set stays locked).**
1. Final models. Arm A (the proposed model of Gate 1) and arm C: cross-validation ensemble = mean P(IDH-mutant) of
   their 15 existing fold models (5 folds x 3 seeds, Gates 1-2), not retrained; the segmentation-robust model (B1
   below) the same way. Radiomics+age (radiomics+age__nested), volumetric+age (volumetric+age__logreg) and age only
   refitted once on all 189 development patients (first post-treatment examination) with the Gate 0 code, selection
   procedure (inner 3-fold CV) and seed.
2. Thresholds. For every model, the Youden threshold of its pooled out-of-fold development predictions (visit 1; deep
   models: mean over seeds), computed on the Mac before the held-out set is opened, written to final_thresholds.json
   and recorded (SHA-256) in DECISIONS_LOG.
3. Primary endpoint, external check (UCSD-PTGBM), the 12 held-out pairs, RQ3 on the held-out and UCSD-PTGBM patients
   and PDGM 1p/19q: as protocol v6 (sections 7-8). Their code is written, rehearsed and frozen in a further addendum
   after the supervisors' answer and before any held-out access.
4. Primary comparison on the held-out set (correction of 2026-12-02, before any held-out access): the formal
   comparator of the proposed model (arm A) is the NESTED radiomics plus age pipeline (radiomics+age__nested;
   protocol v6, agreed with the supervisors), Holm-corrected as before; volumetric plus age (volumetric+age__logreg) is
   reported as the essential benchmark. This replaces the earlier list "Primary comparisons" at the top of this file
   (L1 radiomics model `B_pyradiomics_expert+age_l1_logreg__idh` and the multi-task baseline B4), written before
   protocol v6; the multi-task model is a secondary comparator.

**B. Development part (runs now; development patients only: no held-out, PDGM or UCSD-PTGBM image, mask or label).**
1. **Segmentation-robust model** (protocol v6, sections 6.3 and 7): arm A in every setting (architecture, random
   initialisation, age input, cross-entropy only, optimiser, schedule, 150 epochs, batch 8, the same 5 outer folds,
   the same 20% inner-validation patients, seeds 0-2, best epoch = highest inner-validation IDH AUROC with expert
   masks), except the training masks: at every draw the expert mask with probability 0.5, otherwise one of the five
   nnU-Net fold-model masks (uniform), with a random dilation or erosion of 1-2 voxels (configs/preprocessing.yaml
   mask_sampling; radiogenomics.data.ScanSet mode "sample"). For this, the five fold-model masks of all 380
   development examinations are generated (training input only; a fold model may have seen a training examination;
   the outer fold's masks are never used in its training). Out-of-fold predictions with expert masks. Reported
   descriptively: out-of-fold AUROC (visit 1, mean over seeds) with 95% CI and the paired difference vs arm A (DeLong),
   no decision. Separation audit of every fit as in Gates 1-2 (fatal on any overlap).
2. **RQ3 on the development patients** (protocol v6, section 7). Patients: the 94 segmentation-eligible development
   patients, both examinations; automatic mask = the Stage 4 mask from the patient's eligible fold model (no TTA).
   Error definitions: missed small ET = an expert ET component of 11-200 voxels (26-connectivity) that no automatic
   ET component of >= 11 voxels overlaps (E6, radiogenomics/error_analysis.py); false ET = component level, as in
   Paper 1: any automatic ET component (26-connectivity) of more than 10 voxels with no voxel overlapping the expert
   ET, in every examination, including those whose expert mask has ET (correction of 2026-12-02, before any run: it
   replaces the scan-level E6 definition "expert mask without ET" for RQ3; g12/rq3masks.py). Conditions per examination
   (MRI, crop rule, preprocessing and classifier unchanged; only the mask varies): expert; automatic (combined effect);
   single corrections starting from the automatic mask, all other voxels unchanged: each missed small ET component
   restored from the expert mask (one condition per component), each false ET component relabelled to the expert
   labels of its voxels (one condition per component). Models: radiomics+age__nested (per outer fold refitted on the
   other four folds with the Gate 0 code and seed; the refits must reproduce the Gate 0 out-of-fold predictions,
   largest difference reported), arm A and the segmentation-robust model (the fold models of the patient's own outer
   fold, mean over seeds 0-2); volumetric+age__logreg descriptive in addition. Features for each condition with the
   Gate 0 extraction code and settings. Outcomes, visit 1 = main set (visit 2 descriptive): combined change
   dp = p(automatic) - p(expert); attributable change dp = p(corrected) - p(automatic); classification at the
   threshold of the evaluated fold = Youden threshold of the pooled out-of-fold expert-mask predictions of the other
   four folds (no label of the evaluated fold); crossings counted, and split into corrections (new class = true
   class) and introduced errors. Summaries: median (IQR) and mean |dp| with patient-level bootstrap 95% CI (2000,
   stratified by IDH), number (%) of crossings, McNemar test of expert vs automatic classification; robust minus
   arm A difference in mean |dp| (paired bootstrap CI): whether robust training reduces the sensitivity to errors
   (descriptive). Development ALPTDG results are reported separately from held-out ALPTDG and UCSD-PTGBM.
3. **Refits and thresholds** of A1-A2 (Mac, development patients only).
4. **Operation:** Lambda gpu_1x_a100_sxm4 only (main run + helper instances claiming jobs on amel-filesystem, as on
   2026-12-01; a finished job is copied to amel-filesystem before its claim is marked done), no time or cost limit,
   stuck-run rule (60 min without progress and GPU idle: save, FAILURE.md, terminate), automatic termination, lock of
   this frozen file + code + inputs checked before every job. Radiomics extraction, refits, RQ3 statistics and the
   reports run on the investigator's Mac (Gate 0 environment for the radiomics code).

**C. Conditional items (run only if the supervisors approve; otherwise not run, or computed but not reported).**
(a) Independent nnU-Net retrain without any UCSF-ALPTDG or UCSD-PTGBM patient, and its masks (protocol v6, point
10.2): pre-registered in detail before it runs; not run now. (b) XAI, exploratory, development folds only, computed
now and reported only if approved: region ablation of arm A (each region token in turn replaced by the learned
absent-region token; dp per region and examination, visit 1, mean over seeds; mean dp and mean |dp| with bootstrap
95% CI, overall and by IDH status); standardised coefficients of volumetric+age__logreg refitted on all 189 (features
standardised inside the pipeline), with patient-level bootstrap 95% CIs (2000 resamples stratified by IDH, the whole
pipeline refitted per resample, coefficient 0 when a feature is dropped, selection frequency reported).

**D. Waiting for the supervisors (not run, held-out locked):** automatic masks of the held-out and UCSD-PTGBM
patients, the held-out test, the UCSD-PTGBM check, the held-out pairs, RQ3 on held-out and UCSD-PTGBM, PDGM 1p/19q,
the nnU-Net retrain.

## Phase 1: feasibility gates (configs/phase1.yaml, written before any result)
All gates use **all 5 cross-validation folds** (no 2-fold start), out-of-fold predictions pooled over the folds,
patient-level bootstrap 95% CIs. Primary metric: post-treatment binary IDH AUC. No margins.

| Gate | Where | Runs | Pass criterion |
|---|---|---|---|
| 0 | laptop, CPU, expert masks | classical models (age only, B1, B2, with and without age; E1 / E2 / E5; both tasks); paired pre/post (RQ1); treatment strata | **age + radiomics beats age only** on post-treatment binary IDH: 95% CI of the AUC difference above 0 |
| 1 | Lambda | E2 proposed and B4, seed 0, 5 folds (10 runs) | proposed - B4 >= 0 and proposed - age + radiomics >= 0 (IDH AUC, best epoch); CIs reported, "clear" if the lower bound > 0 |
| 2 | Lambda | E2 without SupCon (abl3), seed 0, 5 folds (5 runs; proposed shared with Gate 1) | SupCon improves post-treatment IDH AUC, or the agreement of the two post-treatment time points (kappa up or mean abs dp(IDH) down) |

The remaining runs of scripts/grid.txt start only after a written decision on the three gates (date: ________).

## Literature
A systematic search (docs/literature_search_protocol.md: PubMed, Scopus or Web of Science, arXiv; strings, date,
inclusion criteria) is run before the introduction is written.

## Known limitations (to state in the paper)
- Selection bias of UCSF-ALPTDG: patients with two post-treatment scans survived long enough to be scanned twice,
  which is more common with IDH-mutant tumours (about 54% IDH-mutant among the labelled ALPTDG patients vs about 20%
  in PDGM).
- Treatment depends on the genotype: even without treatment inputs, post-treatment image changes (radiation effects,
  resection cavity) may carry genotype information indirectly. Stratified results are reported.
- Age is a strong IDH predictor; the image models are always compared with age only and with age + radiomics.
- The nnU-Net encoder (and B4's U-Net) was trained for segmentation on BraTS 2024, which includes most UCSF-ALPTDG
  scans (468 of 596 in its CV pool): genotype labels were never used, but the encoder may have seen the images
  (ablation 6, random initialisation, measures what the initialisation contributes).
- Few pre-operative codeleted patients (13) and only 13 strictly clean ALPTDG patients for RQ3: wide CIs.


## Amendment to protocol v6, made after the development results and before any held-out or external evaluation

**Approved: supervisors (Pr. Cirrincione, Mrs. ElBedoui), by email of 3 and 4 December 2026. Frozen with the dated copy of this file (SHA-256 in the lock and in DECISIONS_LOG.md).** Paper 2 (post-treatment IDH radiogenomics). Date: 3 December 2026 (revised after the clarifications requested by Mrs. ElBedoui). This draft becomes binding only when it is frozen (dated read-only copy, SHA-256 and lock) before any of the analyses below and before any held-out or external access.

Context. This amendment is written after the development results were known: Gate 0; Gate 1 (CONTINUE; arm A minus nested radiomics + age 0.019, 95% CI −0.012 to 0.048); Gate 2 (INCONCLUSIVE for arms B and C); and the development part of stage 6 (segmentation-robust model; RQ3 on the 94 eligible development patients). No held-out UCSF-ALPTDG, held-out UCSF-PDGM or UCSD-PTGBM image, mask, label or prediction has been used.

### 1. Primary endpoint and final models (unchanged)

The primary endpoint remains as frozen: patient-level AUROC for documented binary IDH status, first post-treatment examination, the 46 held-out UCSF-ALPTDG patients, expert masks; formal comparator: the nested radiomics + age pipeline (Holm correction as frozen); volumes/shape + age is the essential benchmark. **Nothing in sections A–K changes the primary endpoint or its analysis; sections A–K are additional and are not decision criteria.**

Final models, as frozen in the stage-6 pre-registration (2 December 2026; frozen copy SHA-256 b7bc9727…, section A1–A2; it was re-frozen the same day as 9352a1df… with an identical text, only because a file name in the launch code was corrected, which changed the code hash recorded in the frozen copy). Protocol v6 (§8–§9) states only that "the held-out test set of 46 patients [is] used once for the final evaluation" and that "for the final test, the Youden threshold is selected on the pooled out-of-fold development predictions and then frozen"; it does not define how the final deep model is built. The stage-6 pre-registration defines it as follows, and the email of 2 December ("trained on all development patients") should be read in this sense: each of the 15 fold models was trained on four of the five development folds, so the ensemble as a whole uses all 189 development patients, but no single deep model is retrained on all 189.

- **Arm A (proposed model):** the 15 existing fold models of Gates 1–2 (5 outer folds × seeds 0–2; run gate12_20261130_1451; best epoch = highest inner-validation IDH AUROC); final probability = **mean P(IDH-mutant) over the 15 models**. Checkpoints (run, best epoch, path, SHA-256): Annex B. Arm C, the segmentation-robust model and the imaging-only model are built the same way (secondary).
- **Thresholds of the deep models:** Youden threshold of the pooled out-of-fold development predictions (visit 1, mean over seeds), **recomputed from the deterministic re-inference of section B** and frozen before the held-out set is opened. The current values (arm A 0.3950, arm C 0.5244, robust 0.6204; mixed-precision inference) are superseded once recomputed.
- **Nested radiomics + age and volumes/shape + age:** refitted once on all 189 development patients with the Gate 0 code, selection procedure and seed (3 December 2026); thresholds from the Gate 0 pooled out-of-fold predictions: **0.4886** and **0.5041** (CPU, exactly reproducible; not affected by section B). SHA-256: radiomics+age__nested.joblib d1a42281…4dcd64; volumetric+age__logreg.joblib c7af5a1d…ec24a; final_thresholds.json c3b88f29…07152 (full values in Annex B).

### A. Independent segmentation model (descriptive)

One nnU-Net 3d_fullres model trained on all remaining cases (nnU-Net "all" fold), neither a cross-validation nor one fold of a split. Training set: BraTS 2024 training and additional training cases after removal of every case whose BraTS patient number belongs to a UCSF-ALPTDG or UCSD-PTGBM patient (all time points) and of the whole UCSF and UCSD sites: **825 scans / 275 patients** (Duke 474 / 138, Missouri 320 / 123, Indiana 31 / 14). **Plans:** the current plans were generated from the fingerprint of all 1,350 BraTS 2024 training cases (Dataset902), which included UCSF (596 scans, all UCSF-ALPTDG examinations) and UCSD (160 scans). They are therefore **regenerated** with nnU-Net's planner on the fingerprint of the 825 cases only; the trainer is unchanged (nnUNetTrainer_BratsV1). Result (computed on 3 December 2026; the same procedure applied to the 1,350 cases reproduces the current plans exactly): spacing 1 × 1 × 1 mm, patch 128 × 160 × 112, batch size 2, identical U-Net (6 stages, 32–320 features); only the median image size changes (142 × 171 × 134 instead of 142 × 175 × 136). Because spacing and normalisation (per-image z-score) are unchanged, preprocessing is unchanged; extra time about 10 minutes, no additional GPU time. Training: 1,000 epochs; final checkpoint; no validation split, no early stopping, no checkpoint selection and no post-processing tuned on any data; no UCSF-ALPTDG or UCSD-PTGBM examination is used for training or for any choice. The existing eligible-fold results (94 development, 27 held-out, and 112 of the 122 analysed UCSD-PTGBM patients (113 of 123 including the inferred-IDH patient)) are kept and reported as a separate analysis.

### B. Numerical-reproducibility rule (descriptive analyses; methodological correction)

Within every mask comparison only the mask changes. All probabilities of a comparison (expert mask, automatic mask, each single correction; eligible-fold and independent masks) come from one deterministic inference pass: evaluation mode, float32 (no mixed precision), TF32 disabled, deterministic cuDNN (no autotuning), deterministic algorithms, batch size 1, one GPU type. **Repeatability check (defined before the freeze):** for each of the 60 fold models (arm A, arm C, robust, imaging-only; 15 each), 12 conditions of its own fold are drawn at random (seed 2026) among all its conditions (expert, automatic, corrections) and run a second time in reverse order (720 repeats); the comparison is the maximum and the 95th percentile of the absolute difference in P(IDH-mutant). The maximum is the numerical floor: an effect whose absolute value is below it is reported as "below the numerical resolution". The development deep-model analyses (out-of-fold expert-mask predictions of the 189 development patients, all RQ3 conditions, region ablation) are recomputed under this rule; previous outputs are kept and marked as superseded. Radiomics analyses are unaffected (reproduced exactly). Reason: Annex A.

### C. Paired accuracy versus robustness (descriptive)

On the same eligible patients, for each model (arm A, nested radiomics + age, volumes/shape + age, arm C, robust model): AUROC with expert masks, AUROC with automatic masks and their paired difference; mean absolute change in P(IDH-mutant); threshold crossings split into corrections and new errors. Between-model comparisons use paired patient-level bootstrap 95% CIs (2,000 resamples, stratified by IDH). Reported per mask source (eligible fold; independent model) and per cohort. UCSD-PTGBM estimates follow the interpretability rule of Annex C (specificity interpretable; sensitivity, AUROC and calibration descriptive).

### D. False versus missed enhancing lesions (exploratory)

False and missed enhancing components are **not interpreted before the deterministic re-inference** (section B). Definitions as frozen (missed small component: expert component of 11–200 voxels not overlapped; false component: automatic component > 10 voxels without overlap with the expert enhancing tumour). Effects by component volume (11–50, 51–200, > 200 voxels); the probability change is reported separately from a change of classification; patient-level clustering: patients with several components are counted once (mean over their components), with a cluster bootstrap (patients resampled with all their components). Exploratory throughout; an error type with fewer than 20 patients is labelled as such.

### E. Imaging beyond age and time since surgery (descriptive)

The time-since-surgery strata are kept. Added: model 1, logistic regression with age and time since surgery; model 2, the same plus the out-of-fold **imaging-only score** (arm A trained without age; Gate 1 AUROC 0.871). Out of sample by cross-fitting on the same 5 development folds: for each fold, both models are fitted on the other four folds and predict the held-out fold (time since surgery imputed with the training-fold median); pooled out-of-fold AUROC of each model and paired patient-level bootstrap 95% CI (and DeLong p) of the difference. Secondary: the same with the combined MRI-age score (arm A), described as "incremental value of the combined MRI-age score". Time since surgery is never an input of the primary model.

### F. Additional external cohorts (exploratory; none planned)

None planned; a cohort would be added only by a further amendment, before any use, if its documented IDH counts, treatment status, sequences and overlap with the BraTS training data justify it.

### G. Fixed model scope (applies to all descriptive and exploratory analyses)

Arm A principal; nested radiomics + age formal comparator; volumes/shape + age essential benchmark; arm C and the segmentation-robust model secondary; no new architectures or loss functions. Region ablation is exploratory, with no causal or biological interpretation.

### H. Wording of non-significant results (all descriptive and exploratory analyses)

"No statistically significant difference was detected", with the confidence interval; never an absence of change or equivalence.

### I. Execution summary before the final evaluation

Before the held-out and external sets are opened, a brief execution summary (frozen thresholds, final-model checkpoints and SHA-256, masks and QC, the repeatability floor, the development results of sections A–E) is sent to the supervisors. The single final evaluation runs only after their confirmation. The primary endpoint and the formal comparator remain as in protocol v6.

### J. Protocol v6 analyses still to be completed (unchanged from v6)

- 3-class molecular subtype (secondary endpoint): inferential in the development folds, descriptive on the held-out set.
- Measured-labels-only sensitivity analysis at the final evaluation.
- Systematic literature search (docs/literature_search_protocol.md), run before the introduction is written.
- The 12 held-out pre/post pairs (descriptive) and PDGM 1p/19q (exploratory), at the final evaluation.

### K. Protocol v6 items not run, submitted for decision

| Item | What protocol v6 says | Why not run | Cost if run | Proposal |
|---|---|---|---|---|
| a. Ablations without region tokens and without the absent-region token | §6.3: ablations and secondary analyses of the proposed model | The model scope is fixed (section G) and the region-token model showed no advantage over the simpler models in Gate 1 | 30 runs, about 20 GPU-h, about USD 40 | Not run; reported as a limitation |
| b. nnU-Net-initialised model | §5.1, §6.3: descriptive secondary analysis on the 30 encoder-eligible patients | The primary model is randomly initialised (approved change of v5) | 15 runs (5 folds × 3 seeds), about 10 GPU-h, about USD 20 | Not run; the independent nnU-Net of section A is used for masks only |
| c. Net reclassification and decision-curve analysis | §10.4, optional addition (c): incremental value of imaging over age | Optional; awaiting the supervisors' agreement | No GPU; Mac only | Run as descriptive analyses on the development folds |

### Timeline and cost

| Step | Resource | Duration | Cost (USD) |
|---|---|---|---|
| Approval, freeze | supervisors, Mac | 1–2 working days | 0 |
| Data upload for A (594 preprocessed training cases 16.2 GB + 231 additional cases 4.3 GB) | cheapest instance | about 1–2.5 h | about 2–4 |
| Independent nnU-Net: planning, preparation, training (about 17–22 h), development masks, QC (A) | 1 A100 | about 21–26 h | about 45–52 |
| Deterministic re-inference incl. independent masks (B), after A | 1 A100 | about 2–3 h | about 4–7 |
| Development analyses (C, D, E; radiomics on the new masks); execution summary (I) | Mac | about 4–6 h | 0 |
| Single held-out and external evaluation, after confirmation | 1 A100 + Mac | about 6 h + 4 h | about 12–15 |
| **Total** | | **4–5 working days** | **about 65–75** |

### Annex A. Diagnosis of the difference between re-inference and stored predictions (maximum 0.0059)

| Item | Finding |
|---|---|
| Observation | Stage-6 re-inference of arm A with expert masks differed from the stored out-of-fold predictions by at most 0.0059 (per run); radiomics refits reproduced exactly (0.000). |
| Inputs | Identical bit for bit (image, crop, regions, region flags, descriptors; three scans incl. the largest difference); same checkpoint, fold assignment and seed averaging. |
| Cause | GPU numerics: bfloat16 mixed precision, TF32, cuDNN autotuning and batch composition differed between training-time and stage-6 inference. Differences vary between seeds (rank correlation 0.16–0.24) and are largest near p = 0.5. |

| abs(difference) | Median | 95th percentile | Maximum |
|---|---|---|---|
| Arm A, per run (564 predictions) | 0.00001 | 0.0013 | 0.0059 |
| Robust model, per run (564) | 0.00001 | 0.0010 | 0.0051 |
| Arm A, mean over seeds (188 examinations) | 0.00005 | 0.0008 | 0.0027 |
| Robust model, mean over seeds (188) | 0.00005 | 0.0008 | 0.0019 |

RQ3 effects of arm A below 0.0027: 35 of 94 combined effects (first examination); 76 of 113 single-correction effects.

### Annex B. Final-model checkpoints (arm A) and frozen comparator files

Path: ~/amel-filesystem/paper2/gate12/runs/gate12_20261130_1451/jobs/train__armA__true__f<fold>_s<seed>/best.pt (SHA-256 from the run's own SHA256SUMS; recomputed on the instance before use). Arm C, robust and imaging-only: drafts/final_model_checkpoints.csv.

| Fold / seed | Best epoch | SHA-256 of best.pt |
|---|---|---|
| f0 / s0 | 24 | 6dffa5a40bf9903f610d13fbb5b772ae91467177c262410056f556b9eb839753 |
| f0 / s1 | 39 | e7663b28c8f5a04f3409ba1dbda6416013cc9715f13bfd136f33bf35b8de9dcd |
| f0 / s2 | 9 | 80dc889d8c209eabd79016da320c4559ffbb3d908f7271153258939c20749019 |
| f1 / s0 | 4 | 9e4e1bb95e3c7df53fadd0d1d3034ef5e86f98dc5ba1a30a525e195f4f41997c |
| f1 / s1 | 4 | 8f1233d8fc3102ad10e6eb2ebe839d6277ca561ec865c107f96f48500c162d95 |
| f1 / s2 | 34 | 39be5ddcf190e556876d2972223e4e5590b41aeb7c47503496102100a5db3e2a |
| f2 / s0 | 44 | 6f73f2c25f6a29c8dba7006295f4bd78f54c1e2b357c0b04c4407c724143508e |
| f2 / s1 | 49 | 7dbdfca0b54eb6ec04a0527efd885730feb8d2e2052653b9c3a3a8804328dfaa |
| f2 / s2 | 4 | 8fa01953e6a32a37da9d717dd1ef1de86a9c39e2f400ae7776fb3a5ae0fd5fd3 |
| f3 / s0 | 4 | a6e5dc93f3086f377952326fbc513142946451ba6796a42c13f22d20c4a94249 |
| f3 / s1 | 19 | f9b9a0ff99f5c17d0e321e3486617b583d4f786c0418fd5eebefe4180710236f |
| f3 / s2 | 9 | 939ef0dadbdbbef59090aeed982ebd21939cd249b7e31bd4872e0a3c19948df8 |
| f4 / s0 | 9 | 668e74f2b38dfec6550efd7f70372a28d0040af8643908295651cc69ed8cb801 |
| f4 / s1 | 14 | 9c7af2c7a0b3103c60c2d93fc909df9cc9ab235576e6d7561d92ca437707b730 |
| f4 / s2 | 19 | fdf112ded0001a82c884a0bd4ae54b983d51b95c09b1f9aa967275e3e16c500c |

| Comparator file (refit on 189; 3 December 2026) | SHA-256 | Threshold |
|---|---|---|
| radiomics+age__nested.joblib | d1a42281c40c502bdc0c565cc4df64de976b425afe3701415f38f31d0e4dcd64 | 0.4886 |
| volumetric+age__logreg.joblib | c7af5a1d642db9c23a38f0e2dcfc94c00013d74d9445b89eda62c16a647ec24a | 0.5041 |
| final_thresholds.json | c3b88f295f0b8ba5cb1eb8d1894e9720f847f1dc90e30cde0c74b545a4407152 | — |

### Annex C. UCSD-PTGBM cohort flow (clinical table and counts only)

| Step | Patients (IDH-mutant / IDH-wildtype) |
|---|---|
| Clinical table | 178 |
| Without documented IDH (excluded) | 54 |
| Genotype conflict (PID1460, excluded) | 1 |
| Documented IDH | 123 (13 / 110) |
| Inferred IDH excluded from the external estimates (PID1440, mutant) | 122 (12 / 110) |
| Day-of-surgery examination (PID1390_01; cavity label present: post-operative, kept) | 122 (12 / 110) |
| Eligible-fold automatic masks | 112 of 122 (10 / 102); 113 of 123 (11 / 102) incl. PID1440 |
| Independent nnU-Net masks (A) | 122 of 122 (12 / 110), by construction |

Interpretability (≥ 20 patients per class): specificity, 110 IDH-wildtype, interpretable; sensitivity, 12 IDH-mutant, descriptive; AUROC, 12 IDH-mutant, descriptive; calibration, 12 events, descriptive.

### Annex D. Protocol v6 items: status

| Item (protocol v6) | Status |
|---|---|
| Ablations (no region tokens; no absent-region token; expert masks only during training) (§6.3) | Not run; expert-masks-only training = arm A; decision: section K(a). |
| nnU-Net-initialised model on the 30 encoder-eligible patients (§5.1, §6.3) | Not run; decision: section K(b). |
| RQ1 (PDGM vs ALPTDG) | Development part done (Gate 0: age only and radiomics + age, PDGM development folds). |
| Within-pair analysis (58 pairs) | Development pairs done descriptively (Gate 0, out-of-fold); 12 held-out pairs: section J. |
| 3-class subtype (secondary) | To be completed: section J. |
| Measured labels only (sensitivity) | Done in Gate 0 (184 patients, 5 inferred removed); final evaluation: section J. |
| Duplicates | Done before the split (duplicate check, split v2, SHA-256 70c678c8…). |
| Literature search | Protocol written; search to be run: section J. |
| Optional addition (c): net reclassification and decision-curve analysis; 1p/19q within IDH-mutant | 1p/19q within IDH-mutant (development) done in Gate 0; PDGM 1p/19q: section J; NRI and decision curves: section K(c). |


## Addendum to the amendment of protocol v6: QC failures; E and K-c at the final evaluation (6 December 2026, revised 7 December 2026)

**Status: CONFIRMED AND FROZEN, BINDING (decision of Mrs. ElBedoui of 7 December 2026 and confirmation of 7 December 2026, relayed by the investigator; frozen 2026-12-07 10:06:16 CET). Items 1 and 2 are adopted.** Written on 6 December 2026, after the development results, in answer to
the supervisors' clarifications. Revised on 7 December 2026 after the decision of Mrs. ElBedoui (items 1.6, 2.2 and
2.6). No held-out UCSF-ALPTDG, PDGM held-out or UCSD-PTGBM image, mask, label or prediction has been opened. The draft
becomes binding only after two steps:
1. The supervisors confirm it.
2. It is frozen as a dated read-only copy, with its SHA-256 recorded in DECISIONS_LOG.md and in the lock, before any
   of those sets is opened.

Item 1 is the proposed rule. Item 2 is a proposal for the supervisors' decision; it is adopted only if they approve it.
Nothing here changes the primary endpoint, the formal comparator, the final models or the frozen thresholds.

### Item 1. Automatic masks that fail QC (held-out UCSF-ALPTDG, PDGM held-out, UCSD-PTGBM)

1. **QC definition (unchanged).** As in g12/masks.py, with configs masks.min_lesion_voxels = 100. An automatic mask
   passes QC when both hold:
   - its labels are within {0, 1, 2, 3, 4};
   - it contains at least 100 lesion voxels.

   The QC is applied to every automatic mask of these sets: the eligible-fold Stage 4 masks and the independent-model
   masks. It uses the automatic mask only. The list of failed examinations is written, with its SHA-256, before any
   IDH label of the set is used. The Dice with the expert mask is reported but is not a QC criterion. A mask that
   passes QC is never excluded for a low Dice.
2. **Exclusion from the automatic-mask analyses of that mask source only.** An examination whose automatic mask fails
   QC is excluded from every analysis that uses that mask: RQ3 / section C combined effect, section D, the attributable
   effects and the between-model comparisons. Within those analyses the patient is removed from both conditions
   (expert and automatic), so the comparison stays paired. The patient remains in every expert-mask analysis, and in
   the analyses of the other mask source if that mask passed QC. Expert-mask analyses include the primary endpoint,
   the formal comparison, J and item 2 if approved.
3. **Never replaced.** A failed mask is not replaced by any of the following:
   - the expert mask;
   - the other mask source;
   - another examination of the same patient;
   - a re-segmentation with other settings, test-time augmentation or post-processing.
4. **Counted and reported.** Per cohort and mask source, the following are reported in the patient flow and in every
   affected table ("n analysed of n eligible"):
   - the number of failed masks;
   - their examination identifiers;
   - the failed check;
   - the expert-mask lesion volume (descriptive).
5. **Sensitivity analysis.** The automatic-mask analyses are also reported with the failed examinations included,
   using the mask as produced, and are labelled as a sensitivity analysis. A deployed pipeline would produce such
   masks.
6. **Development set (decision of 7 December 2026, Mrs. ElBedoui).** No exclusion rule was frozen for the development
   analyses, so the development results stay as run.
   - Main development result: the 189-patient analysis (independent masks, including UCSF-ALPTDG__PID0213_time1 with
     its empty mask).
   - Reported alongside as a sensitivity analysis: the 188-patient analysis, with the failed QC mask excluded
     (FINAL/qc_sensitivity_indep.md).

### Item 2 (proposal, for the supervisors' decision). Sections E and K-c at the final evaluation

**Reason.** In the development folds, E and K-c were cross-fitted with one table of out-of-fold imaging scores. For
outer fold k, the second-stage training scores came from fold models trained with fold k, so the procedure is not
fully nested and the development values are potentially optimistic. They are marked as such in the audit trail.

1. **Imaging-only regressions, frozen before opening.** Fitted once on all 189 development patients (visit 1) with
   their out-of-fold imaging-only scores (deterministic pass c, mean over seeds):
   - E model 1: age + time since surgery;
   - E model 2 (primary E line): the same + imaging-only score;
   - K-c: age only, and age + imaging-only score.

   Settings as in the development analysis: standardisation + logistic regression, sklearn defaults, max_iter 1000.
   Time since surgery is imputed with the development median. The coefficients, scalers (means and standard
   deviations) and imputation median are saved with SHA-256 before any held-out access.
2. **Secondary E regression, its own frozen analysis: age + time since surgery + arm A score.**
   - Fitted once on the 189 development patients (visit 1) with their out-of-fold arm A scores (deterministic pass c,
     mean over seeds), with the settings of item 2.1.
   - Applied once to the final 15-model arm A ensemble scores of the 46 held-out UCSF-ALPTDG patients (item 2.3).
   - Its coefficients, scaler and imputation median are frozen with SHA-256 together with the imaging-only
     regressions of item 2.1.
   - Arm A already includes age, so this analysis assesses the incremental value of the combined MRI-age score over
     age + time since surgery. It is compared with E model 1, as in the development analysis. Results are descriptive.
3. **Held-out scores.** Deterministic inference rule of section B, expert masks, first post-treatment examination, the
   46 held-out UCSF-ALPTDG patients. These patients were never seen by any fold model.
   - Item 2.1: the final imaging-only ensemble, the mean P(IDH-mutant) of the 15 imaging-only fold models.
   - Item 2.2: the final arm A ensemble, the mean P(IDH-mutant) of the 15 arm A fold models (combined MRI-age score).
4. **Outputs (descriptive).**
   - E: AUROC of model 1, model 2 (imaging-only score) and the secondary regression (arm A score); the paired
     difference of each to model 1 (patient-level bootstrap 95% CI, 2,000 resamples stratified by IDH; DeLong p).
   - K-c: continuous NRI (events and non-events), IDI with 95% CIs, and net benefit at threshold probabilities 0.10 to
     0.90.

   Section H wording applies; there is no claim of clinical utility. Time since surgery is never an input of the
   primary model.
5. **Scope and limitation.** Held-out UCSF-ALPTDG only (the cohort of the primary endpoint); not PDGM or UCSD-PTGBM.
   The second-stage models are trained on out-of-fold scores (one fold's three models per patient) and applied to
   15-model ensemble scores, without recalibration.
6. **Development values (decision of 7 December 2026, Mrs. ElBedoui).** The cross-fitted development values of E and
   K-c are kept. The development E gain of 0.084 (95% CI 0.035 to 0.139; imaging-only score) is labelled "potentially
   optimistic (not fully nested)". The same label applies to the secondary E line (+0.093, 0.044 to 0.146) and to
   the K-c values of age + imaging-only score.
