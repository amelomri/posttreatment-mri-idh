# Operational specifications fixed on 10 Dec 2026 before unblinding

Decisions of the investigator, 10 December 2026, 13:00 CET. All were made blind: no held-out UCSF-ALPTDG, PDGM held-out
or UCSD-PTGBM label, prediction, image, mask or LOCKED table had been opened. They fill in details of analyses
already named in the frozen texts and add no new analysis. They change nothing in the frozen texts, which are:
- protocol v6 (PDF 4646744f…);
- PREREGISTRATION.md (frozen copy e5000994…), including stage 6, the amendment (46c80c3e…) and the addendum
  (53a1d9cf…);
- lock 507f14b8….

They are reported word for word as an appendix of REPORT_FINAL.md.

Abbreviations: "PREREG" = PREREGISTRATION.md (frozen copy above); "stage 6" = its section "Final stage (stage 6)";
"amendment" = its section "Amendment to protocol v6"; "Gate 0 rule" = its section "Gate 0 criteria, protocol v6".

## 1. Multi-task model

**Specification.**
- Secondary comparator on the 46 held-out UCSF-ALPTDG patients: AUROC only.
- Final probability: the mean P(IDH-mutant) of its 15 fold models, under the deterministic inference rule B.
- Paired difference vs arm A: descriptive.
- Not in the Holm family.

**Frozen text.**
- Stage 6 A4 ("Primary comparison on the held-out set"): "…the multi-task model is a secondary comparator."
- Stage 6 A1: "cross-validation ensemble = mean P(IDH-mutant) of their 15 existing fold models (5 folds x 3 seeds,
  Gates 1-2), not retrained".
- Amendment B: "evaluation mode, float32 (no mixed precision), TF32 disabled, deterministic cuDNN (no autotuning),
  deterministic algorithms, batch size 1, one GPU type".

## 2. 3D ResNet-18

**Specification.** Not scored at the final evaluation.

**Frozen text.** It is neither a final model (stage 6 A1) nor a comparator on the held-out set (stage 6 A4).

## a. Holm family

**Specification.**
- The family has 1 member: arm A vs radiomics+age__nested.
- Reported: the DeLong p and the Holm-adjusted p (they are equal), with the family size stated.

**Frozen text.**
- Protocol v6 §8: "Holm correction for the primary comparisons."
- Stage 6 A4: "the formal comparator of the proposed model (arm A) is the NESTED radiomics plus age pipeline
  (radiomics+age__nested…), Holm-corrected as before; volumetric plus age (volumetric+age__logreg) is reported as the
  essential benchmark. This replaces the earlier list "Primary comparisons" … the multi-task model is a secondary
  comparator."
- Amendment §1: "formal comparator: the nested radiomics + age pipeline (Holm correction as frozen)".

## b / row 6. RQ2 at the held-out set

**Specification.**
- Models: arm A and arm C only (the final models).
- Patients: the 46 held-out UCSF-ALPTDG patients, first and second post-treatment examinations.
- Measures: ICC, mean absolute difference of the probabilities, and Cohen's kappa. All descriptive.
- Arm B and arm D are not evaluated.

**Frozen text.**
- Protocol v6 §6.2: "For each arm, both patient-level IDH AUROC and agreement across visits (mean absolute
  difference of probabilities, intraclass correlation, Cohen's κ at the decision threshold) are reported".
- Protocol v6 §8, Secondary: "agreement across visits (RQ2)".
- Stage 6 A1 (final models: arm A and arm C).
- The ICC is ICC(2,1), as in the Gates 1-2 addendum, item 3, and g12/stats.py.
- Kappa uses the decision threshold of each model, which is the frozen final threshold (item e).

## c / row 8. RQ1 and the 12 held-out pre/post pairs

**Specification.**
- **The 12 held-out pairs** are scored by the frozen arm A (15-model mean) on both examinations, and reported
  descriptively.
- **PDGM-trained sensitivity classifier.**
  - Refitted once on all PDGM development patients with the Gate 0 code, selection procedure and seed, mirroring
    the stage 6 A1 rule.
  - Threshold: the Gate 0 pooled out-of-fold Youden threshold.
- **RQ1 AUROC on the PDGM held-out patients:** secondary, descriptive.

**Frozen text.**
- Protocol v6 §6.4: "The within-pair probabilities are produced by a single classifier, the primary post-treatment
  classifier …, applied to both examinations of each pair, with the cavity token marked as absent on pre-operative
  examinations. … held-out pairs are scored by the final model at the final evaluation. A classifier trained on PDGM
  and applied to both examinations is reported as a sensitivity analysis."
- Amendment J: "The 12 held-out pre/post pairs (descriptive) … at the final evaluation."
- Protocol v6 §8, Secondary: "Pre-operative (PDGM) vs. post-treatment (ALPTDG) IDH discrimination (RQ1)".
- Gate 0 rule, RQ1: "age only and radiomics plus age (same nested pipeline), AUROC with CI; the difference with
  ALPTDG is descriptive … a PDGM-trained classifier applied to both examinations as sensitivity analysis".
- Stage 6 A1: "refitted once on all 189 development patients … with the Gate 0 code, selection procedure (inner
  3-fold CV) and seed".
- Gate 0 rule: "The final-test threshold (stage 6) is the Youden threshold of the pooled out-of-fold development
  predictions, recorded and frozen."

## d. PDGM 1p/19q

**Specification.**
- Exploratory.
- Models: the nested pipeline and age only.
- Evaluated out of fold on the PDGM development IDH-mutant patients (10 codeleted).
- Held-out patients: predicted probabilities listed only, no AUROC.

**Frozen text.**
- Protocol v6 §8, Exploratory: "Pre-operative 1p/19q codeletion (13 codeleted among 102 IDH-mutant PDGM patients)."
- PREREG Endpoints, Exploratory: "pre-operative 1p/19q (codeleted vs intact within IDH-mutant, UCSF-PDGM, 13
  codeleted patients)".
- Amendment J: "PDGM 1p/19q (exploratory), at the final evaluation."
- Gate 0 rule, exploratory 1p/19q: "same nested pipeline (and age only), AUROC with CI".

## e. RQ3 thresholds

**Specification.** The frozen final thresholds, from FINAL/final_thresholds_deterministic.json (731286b4…):

| model | threshold |
|---|---|
| arm A | 0.3956 |
| arm C | 0.5249 |
| robust | 0.6219 |
| imaging-only | 0.3060 |
| radiomics + age | 0.4886 |
| volumes + age | 0.5041 |
| age | 0.5122 |

**Frozen text.**
- Protocol v6 §7: "crossing of a threshold fixed on development data".
- Protocol v6 §8: "For the final test, the Youden threshold is selected on the pooled out-of-fold development
  predictions and then frozen."
- Stage 6 A2.
- Amendment §1 (deep-model thresholds recomputed from the deterministic re-inference and frozen before the held-out
  set is opened).

## f. UCSD-PTGBM calibration

**Specification.**
- Measures: calibration intercept, calibration slope, Brier score, and a reliability table by decile of predicted
  probability.
- Descriptive, with a flag that there are only 12 events.

**Frozen text.**
- Protocol v6 §8, External check: "UCSD-PTGBM (12 measured IDH-mutant, 110 IDH-wildtype patients): specificity and
  calibration; sensitivity reported descriptively only. Measured labels only."
- Amendment Annex C: "calibration, 12 events, descriptive".

## g. Strict clean set

**Specification.**
- The three quantities of section C, descriptive.
- UCSF-ALPTDG held-out (3 patients): per-patient listing only, no statistics.
- UCSD-PTGBM strict clean patients: descriptive.

**Frozen text.**
- Protocol v6 §5.1, table: "RQ3 is analysed in the per-fold eligible patients…; the strict clean set is reported
  descriptively."
- Protocol v6 §8, Descriptive: "strict clean set".
- Amendment C:
  - "AUROC with expert masks, AUROC with automatic masks and their paired difference";
  - "mean absolute change in P(IDH-mutant)";
  - "threshold crossings split into corrections and new errors".

## Row 7. Time-since-surgery strata at the held-out set

**Specification.**
- Descriptive AUROC within the strata, using the same 730-day cut as in development.
- Class counts are given for each stratum.

**Frozen text.**
- PREREG Clinical variables: "They are used only for stratified results and sensitivity analyses (IDH AUC within
  strata: time since surgery below / above the median …)".
- Gates 1-2 addendum, item 3: "time from the first surgery or diagnosis to the first post-treatment examination, at
  or below vs above the median of the development patients (730 days, the same split as Gate 0, REPORT_2). Within each
  stratum: AUROC with 95% CI (bootstrap stratified by IDH within the stratum) of arm A, radiomics+age__nested and
  volumetric+age__logreg".
