# DRAFT addendum to protocol v6 and its amendment (6 December 2026, revised 7 December 2026)

**Status: DRAFT, NOT FROZEN, NOT BINDING.** Written on 6 December 2026, after the development results, in answer to
the supervisors' clarifications. Revised on 7 December 2026 after the decision of Mrs. ElBedoui (items 1.6, 2.2 and
2.6). No held-out UCSF-ALPTDG, PDGM held-out or UCSD-PTGBM image, mask, label or prediction has been opened. The draft
becomes binding only after two steps:
1. The supervisors confirm it.
2. It is frozen as a dated read-only copy, with its SHA-256 recorded in DECISIONS_LOG.md and in the lock, before any
   of those sets is opened.

Item 1 is the proposed rule. Item 2 is a proposal for the supervisors' decision; it is adopted only if they approve it.
Nothing here changes the primary endpoint, the formal comparator, the final models or the frozen thresholds.

## Item 1. Automatic masks that fail QC (held-out UCSF-ALPTDG, PDGM held-out, UCSD-PTGBM)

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

## Item 2 (proposal, for the supervisors' decision). Sections E and K-c at the final evaluation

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
