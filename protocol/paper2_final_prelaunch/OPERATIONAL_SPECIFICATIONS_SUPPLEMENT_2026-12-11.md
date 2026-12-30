# Supplement to the operational specifications of 10 Dec 2026 (fixed on 11 Dec 2026 before unblinding)

Decisions of the investigator, 11 December 2026, 07:15 CET (answers to the five details listed after the 10 Dec
specifications). All were made blind: no held-out UCSF-ALPTDG, PDGM held-out or UCSD-PTGBM label, prediction, image,
mask or LOCKED table had been opened, and UCSD-PTGBM had not been downloaded.

This supplement completes OPERATIONAL_SPECIFICATIONS_2026-12-10.md (SHA-256
df2ac56edf7fdf13b1e55af40113bdef60adc288896faada4e967949b1c6c3ee), which stays unchanged. Where the two differ, this
supplement applies; only row 7 is replaced. Like the 10 Dec file, it fills in details of analyses already named in
the frozen texts, adds no new analysis and changes nothing in the frozen texts (protocol v6, PREREGISTRATION.md with
stage 6, the amendment and the addendum, lock 507f14b8…). Both files are reported word for word as the appendix of
REPORT_FINAL.md.

Abbreviations as in the 10 Dec file.

## 1. RQ1 on the PDGM held-out patients and the 12 held-out pairs (completes item c / row 8)

**Specification.**
- **Models.** Both Gate 0 RQ1 PDGM models are refitted once on all PDGM development patients (389, the patients of
  the Gate 0 PDGM development folds): age only (age_only) and radiomics + age (radiomics+age__nested). Each uses the
  Gate 0 code, selection procedure (inner 3-fold CV) and seed.
- **Thresholds.** The Gate 0 pooled out-of-fold Youden thresholds (REPORT_2): age only 0.522, radiomics + age 0.121.
- **RQ1.**
  - AUROC with 95% CI of each refitted model on the 100 PDGM held-out patients (pre-operative examination).
  - The descriptive difference PDGM held-out AUROC minus ALPTDG held-out AUROC of the same model, with the 95% CI of
    the shared-patient (joint) bootstrap of Gate 0 (g0/gate0.py, function rq1: one resampling unit per unified
    patient, so a patient in both cohorts is drawn once for both). The ALPTDG side uses the frozen final age-only and
    radiomics+age__nested models (refitted on the 189, stage 6 A1) on the 46 held-out patients.
  - Secondary, descriptive.
- **Pairs, sensitivity analysis.**
  - The refitted PDGM radiomics+age__nested is applied to both examinations of each of the 12 held-out pairs, as the
    Gate 0 code applies the PDGM fold model to the development pairs.
  - The main pairs analysis stays as in item c: frozen arm A (15-model mean) on both examinations, cavity token absent
    on the pre-operative examination.
  - Descriptive only.

**Frozen text.**
- Gate 0 rule, RQ1: "age only and radiomics plus age (same nested pipeline), AUROC with CI; the difference with
  ALPTDG is descriptive, because the cross-cohort comparison cannot isolate the effect of treatment. … a PDGM-trained
  classifier applied to both examinations as sensitivity analysis. Descriptive only."
- Gate 0 configuration (lambda_gate0/configs/gate0.yaml):
  - "models_pdgm: [age_only, radiomics+age__nested]";
  - pairs: "sensitivity_classifier: PDGM fold model (radiomics+age__nested) applied to both examinations".
- Gate 0 code, rq1: "AUROC PDGM - AUROC ALPTDG; joint bootstrap over the patients of both cohorts (a linked patient
  is one unit)."
- Stage 6 A1: "refitted once on all 189 development patients … with the Gate 0 code, selection procedure (inner
  3-fold CV) and seed".

## 2. PDGM 1p/19q held-out probabilities (completes item d)

**Specification.**
- The same nested pipeline (radiomics+age__nested) is refitted once on all PDGM development IDH-mutant patients with
  known 1p/19q, following the stage 6 A1 rule (Gate 0 code, selection procedure and seed).
- Its predicted probabilities of codeletion are listed for the PDGM held-out IDH-mutant patients. There is no AUROC,
  CI or test.
- Age only stays as in item d: out of fold on the PDGM development IDH-mutant patients only.
- The probabilities are computed blind for all 100 PDGM held-out patients. Only the IDH-mutant patients are listed,
  in Phase B.

**Frozen text.**
- Amendment J: "PDGM 1p/19q (exploratory), at the final evaluation."
- Gate 0 rule, exploratory 1p/19q: "same nested pipeline (and age only), AUROC with CI".
- Stage 6 A1 (refit rule), quoted in item 1.

## 3. Time-since-surgery strata (replaces row 7 of the 10 Dec file)

**Specification.**
- Follows the Gates 1-2 addendum, item 3, exactly, and its development code (lambda_gate12/mac/addendum_gate12.py).
- **Patients.** The 46 held-out UCSF-ALPTDG patients.
- **Strata.** Time from the first surgery or diagnosis to the first post-treatment examination: at or below vs above
  the median of the development patients (729.56 days, given as 730 days in the frozen text). The value comes from
  the clinical table and is used only to form the strata. Patients without the value are in no stratum and are
  counted.
- **Within each stratum:**
  - AUROC with 95% CI (bootstrap stratified by IDH within the stratum) of arm A, radiomics+age__nested and
    volumetric+age__logreg;
  - the paired differences arm A minus each comparator (paired patient-level bootstrap stratified by IDH within the
    stratum, 2000 resamples; DeLong);
  - ICC(2,1) between the two post-treatment examinations, with 95% CI, of arms A and C;
  - class counts.
- Arm B is not evaluated at the final evaluation (10 Dec item b), so the ICC covers arms A and C.
- All descriptive.

**Frozen text.**
- Gates 1-2 addendum, item 3: "time from the first surgery or diagnosis to the first post-treatment examination, at
  or below vs above the median of the development patients (730 days, the same split as Gate 0, REPORT_2). Within each
  stratum: AUROC with 95% CI (bootstrap stratified by IDH within the stratum) of arm A, radiomics+age__nested and
  volumetric+age__logreg, and the paired differences arm A minus each comparator. For Gate 2: ICC(2,1) between the
  two post-treatment examinations of arms A, B and C within each stratum, with 95% CI. Time since surgery is used only
  to form the strata, never as a model input (clinical variables rule above)."
- PREREG Clinical variables: "They are used only for stratified results and sensitivity analyses (IDH AUC within
  strata: time since surgery below / above the median …)".

## 4. Multi-task model at UCSD-PTGBM (completes item 1)

**Specification.** Scored on the 46 held-out UCSF-ALPTDG patients only. It is not scored on UCSD-PTGBM.

**Frozen text.** Stage 6 A4 ("Primary comparison on the held-out set"): "…the multi-task model is a secondary
comparator."

## 5. RQ2 measures (confirms item b / row 6)

**Specification.**
- ICC: ICC(2,1), as in Gates 1-2 (g12/stats.py, icc21).
- Cohen's kappa: at the frozen final threshold of each model (arm A 0.3956, arm C 0.5249; file 731286b4…).

**Frozen text.** Protocol v6 §6.2: "Cohen's κ at the decision threshold". Gates 1-2 addendum, item 3: "ICC(2,1)
between the two post-treatment examinations".

## 6. Analysis list

ResNet-18 (10 Dec item 2) and arm B (10 Dec item b) are removed from the analysis list (Part 4 of the pre-launch
report).
