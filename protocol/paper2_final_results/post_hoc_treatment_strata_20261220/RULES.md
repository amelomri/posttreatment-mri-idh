# RULES: post hoc descriptive table of the three treatment strata

Written 21 Dec 2026, before any stratum count by IDH or any AUROC was computed. Requested by Amel Omri after the
supervisors' reply of 20 Dec 2026. The definitions follow Amel's answers of 21 Dec 2026 (answers 1 to 4, quoted below).

**Status: specified in the protocol but not run before unblinding; analysed post hoc after unblinding, descriptive
only. No significance tests.**

Not done: no model fitting, no retraining, no new inference, no significance tests, no p-values, no between-model
differences. Only the frozen predictions are used. The script reads only and writes only into this folder.

## a) The three variables

As listed in the frozen protocol (preregistration_frozen/PREREGISTRATION_addendum_20261207_100616.md, SHA-256
e500099436cb6f10445a6e08c2c884e01253f8a8c7b00faae86f748cf23882b6, lines 35-40): "radiotherapy before the scan
yes / no, chemotherapy before the scan yes / no, on treatment at the scan". A patient's level is the value for the
examination used in the analysis (b).

### UCSF-ALPTDG (development and held-out)

The values are used exactly as stored by the frozen Gate 0 run gate0v6_20261129_1213. Nothing is recomputed.
- Development: outputs/tables/strata_dev.parquet (SHA-256 b302820d0531104cfdad2e3e8f57d4866fb0344c050ecde19c5465f26324ec5a).
- Held-out: outputs/tables/LOCKED_heldout_strata.parquet (SHA-256 ca8c5edaf6cbfa6637d8ec09aeae63298bedecc7fbc3e37078cee20c2eec5a44).
- Columns: rt_before, chemo_before and on_treatment, matched on scan_id.
- How the values were made: the frozen function scan_clinical (src/radiogenomics/clinical.py lines 31-54) wrote
  them from these split-manifest columns (configs/cohorts.yaml lines 76-81):
  - days_scan1_to_rt = "Days from 1st scan to 1st RT start (neg = RT first)";
  - days_chemo_to_scan1 = "Days from 1st chemo start to 1st scan" (positive = chemo started before scan 1);
  - days_scan1_to_scan2 = "Days from 1st scan to 2nd scan";
  - on_tx_scan1 and on_tx_scan2 = "On tx at 1st scan / 2nd scan (c = chemo, rt, n = none)".

Below, d12 is 0 for the first time point and days_scan1_to_scan2 for the second time point.

| Variable | Levels |
|---|---|
| Radiotherapy before the scan | **yes** if days_scan1_to_rt < d12; **no** otherwise; **missing** ("unknown" in the table) if the RT value or d12 is blank |
| Chemotherapy before the scan | **yes** if days_chemo_to_scan1 + d12 > 0; **no** otherwise; **missing** ("unknown") if the chemo value or d12 is blank |
| Treatment at the time of the scan | on_tx_scan1 for time point 1, on_tx_scan2 for time point 2, three levels exactly as coded: **chemo** (c), **RT** (rt), **none** (n); **missing** ("unknown": blank or any other entry). No regrouping. |

Answer 1 (Amel): "keep the three levels exactly as coded by the frozen code (chemo / RT / none), plus missing. No
regrouping."

### UCSD-PTGBM

No frozen derivation exists for UCSD. The rules below are the ones written in November 2026, before unblinding, in
src/radiogenomics/data_checks.py lines 196-200 (descriptive data check).
- Source: data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx (SHA-256
  bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d), sheet "Cinical info" [sic].
- One row per examination, matched to the analysed examination on column "ID", which equals the examination ID
  (base_scan) of the frozen predictions.
- Each value is converted to a number. Text (such as "Unknown") and blanks become missing.

| Variable | Rule | Levels |
|---|---|---|
| Radiotherapy before the scan | R1, column "Days from Acquistion to Date of first radiation" [sic] | **yes** if < 0 (first radiation before the acquisition); **no** if >= 0; **missing** if not a number |
| Chemotherapy before the scan | C1, column "Days from Acquisition to Date of 1st chemo start" | **yes** if < 0; **no** if >= 0; **missing** if not a number. Rule C2 (a blank "1st Chemo type" counted as no) is not used. |
| Treatment at the time of the scan | none | **not available**: the table has no such column |

Columns not used: "Radiation", "1st Chemo type", the Avastin columns and "Other treatment prior to scan".

Amel's answers:
- Answer 2: "R1 (data_checks.py rule, written before unblinding)."
- Answer 3: "C1 (same reason). Do not use C2."
- Answer 4: "UCSD has no "treatment at the scan" variable. Report it as "not available"."

## b) Unit and models

As in the primary analysis: one row per patient, the first post-treatment examination (visit 1), expert masks, and the
frozen predictions only.

Four models:
- arm A (RT-Transformer + age);
- nested radiomics + age (radiomics+age__nested);
- volumes + age (volumetric+age__logreg);
- age only (age_only).

**Development: UCSF-ALPTDG development patients, out-of-fold predictions**
- Arm A: the pass c deterministic predictions,
  ~/paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv (SHA-256
  600514f52cec877edc94d12d5c88841457290f17da8457f0f3343e5202dcb0a3). Variant armA, condition expert, visit 1, mean
  over the 3 seeds (as lambda_amend/mac/amend_analyses.py load(), line 64).
- The other three models: the Gate 0 pooled out-of-fold predictions on the first examination,
  ~/paper2_amend_bundle/inputs/gate0_oof_alptdg.csv (SHA-256
  c15fb63f90ef3fb7ce690542efc5ffe12fe697c2b07ef618c97cdcba5b418db4). Columns radiomics+age__nested,
  volumetric+age__logreg and age_only.
- Labels: ~/paper2_amend_bundle/inputs/labels_dev.csv (SHA-256
  6d7fd83858074a051fae200eb01e4c8b2fbbb3a4dd2e7006ced9799fefa372cb), column idh_binary (1 IDH-mutant, 0 IDH-wildtype).
- Analysed patients: idh_binary 0 or 1, with both prediction sets. Expected: 189.
- Examination: the Gate 0 first examination (column first_exam of outputs/tables/pyradiomics_dev.parquet, SHA-256
  f36a8c5ee7c1b34135ae7f7f508ddcf83332c550df710a7bf239fe66fea05606; metadata columns only). The script stops if, for
  any analysed patient, it differs from arm A's visit-1 examination.

**Held-out UCSF-ALPTDG**
- Predictions: ~/paper2_final_results/FINAL_final_20261218_2210_rerun1/predictions_all_conditions.csv (SHA-256
  d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e). Set alptdg_heldout, condition expert, visit 1.
- Labels: Gate 0 split/v2/patients.csv (SHA-256
  31105c4300398b86169c3e0419694ee4f165d8a3a24fd09a25873d0c0fb525ff, Gate 0 outputs/SHA256SUMS). Only the columns patient_id,
  split and idh are read, by name; split "heldout"; "mutant" = 1, "wildtype" = 0, as phase_b.py labels_heldout.
- Analysed patients: those with a label of 0 or 1, as phase_b.py primary_block. Expected: 46.
- Stratum value: the row of LOCKED_heldout_strata.parquet whose scan_id equals the examination's base_scan, as
  phase_b.py strata_block, line 209.

**External UCSD-PTGBM**
- Predictions: the same file, set ucsd, condition expert (first post-treatment examination; one per patient).
- Analysed patients: the frozen function phase_b.py analysed_ucsd (measured IDH, mutant or wildtype), as row 14 of
  REPORT_FINAL. Expected: 122.
- Labels: ~/paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv (SHA-256
  3ea1a64af9e05e364011b9558542257ec30a73e498f125a5497b43a39a75b51c). Columns patient_id, idh and idh_src.

Before computing anything, the script checks the SHA-256 of every file it reads against the values above, and stops
on any mismatch.

## c) Cohorts

| Cohort | Patients | Variables | Missing |
|---|---|---|---|
| Development (out of fold) | 189 | all three | none |
| Held-out UCSF-ALPTDG | 46 | all three | none |
| External UCSD-PTGBM | 122 | radiotherapy before the scan, chemotherapy before the scan | treatment at the time of the scan (no such column; "not available") |

UCSF-PDGM is not included: it is pre-operative, and treatment-naive by definition.

## d) Minimum-data rule

An AUROC with its 95% CI is reported for a stratum only if the stratum has at least 10 IDH-mutant AND at least 10
IDH-wildtype analysed patients. Otherwise the table says "not estimated (too few patients)". The rule applies to
every level, including missing.

## e) CI method

Patient-level bootstrap with the frozen evaluation code: g12.stats.boot_idx and auc_ci, called as in
lambda_final/mac/phase_b.py strata_block.
- 2,000 resamples, seed 2026 (lambda_final/mac/phaseb_lib.py line 19: B, SEED = 2000, 2026).
- Patients are resampled within each IDH class of the stratum, so the class sizes are kept.
- The 95% CI runs from the 2.5th to the 97.5th percentile.
- Patients are ordered by ID, as in strata_block.
- Each cohort × variable × level gets one set of resamples, shared by the four models.

## Table columns

- cohort, variable, level.
- patients: analysed patients with this level.
- IDH-mutant, IDH-wildtype.
- IDH missing: patients of the same cohort whose first examination has this level but who are not analysed because
  their IDH label is missing. For UCSD, this means no measured IDH (missing, inferred or conflicting), because the
  frozen external analysis uses measured labels only.
- AUROC (95% CI) for each of the four models, or "not estimated (too few patients)".

For UCSD, treatment at the time of the scan appears as one row, "not available".
