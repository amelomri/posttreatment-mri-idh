# Implementation addendum to the final evaluation (11 Dec 2026; approved by the investigator, frozen)

Written blind: no held-out UCSF-ALPTDG, PDGM held-out or UCSD-PTGBM label, prediction, image or mask was opened, and
no LOCKED table except the scan_id and age columns of LOCKED_heldout_age.parquet (decision of 11 Dec 2026 08:20,
DECISIONS_LOG.md). It records how the final code implements the frozen texts and the operational specifications of 10 Dec
(df2ac56e…) and 11 Dec (8c1887f1…), where these do not fix the detail. It adds no analysis and changes no frozen text
(protocol v6, PREREGISTRATION.md e5000994… with stage 6, the amendment 46c80c3e… and the addendum 53a1d9cf…; lock
507f14b8…). Approved by the investigator on 11 Dec 2026 with two clarifications, both included: the unit of the
eligible counts (section 2) and the maximum repeat difference, recorded and reported (section 3). Frozen: SHA-256 in
the final lock and in DECISIONS_LOG.md; reproduced word for word in the appendix of REPORT_FINAL.md.

## 1. A0 gate (every instance, before any held-out or external file is read)

1. GPU: NVIDIA A100-SXM4-40GB (the type of the deterministic passes c and d).
2. Locks: the amendment lock (file SHA-256 and `g12.lock --verify`: code 085f2845…, frozen pre-registration copy,
   split, development inputs) and the final lock (this kit's code, the label-free inputs, the Gate 0 kit copy).
3. Every checkpoint re-hashed: the 75 deep fold models (arm A, arm C, robust, imaging-only, multi-task; 15 each), the
   five nnU-Net folds and the independent nnU-Net.
4. amel-filesystem: no file outside the known areas holds an identifier of a held-out or external examination or
   patient. Not walked: the raw images and this run's own folders. Known areas, listed and not failed: the Gate 0
   runs, inputs and code (the protocol's Gate 0 extraction and LOCKED tables) and the L1 run (file manifests). Any
   other flagged file passes only if its SHA-256 was recorded on the Mac before the freeze (5 SHA-256 values, 7 file
   copies: the frozen split, 3 copies, and four frozen pre-registration copies). Anything else stops the instance.
5. Re-inference of 3 development patients (PID0638, PID0642, PID0652; outer folds 2, 4, 0), every condition of pass c,
   through the final code path. Arm A, arm C, robust, imaging-only: every probability (p_mut, p0, p1, p2) must equal
   pass c exactly (difference 0). **Multi-task**: no deterministic development reference exists (pass c did not
   include it), so its expert-condition visit-1 probability is compared with the stored Gates 1-2 out-of-fold
   probability (mixed precision): |difference| <= 0.02.
6. Radiomics environment: Gate 0 package versions, and the expert-mask features of one development examination
   re-extracted with the Phase A code must equal the Gate 0 development table to a relative difference of 1e-9
   (|a - b| <= 1e-9 x max(1, |b|); some features reach 1e10, where one floating-point step is 2e-6).

## 2. Masks and conditions

- Eligible-fold mask (amendment B): g12.inputs.mask_source rule (first BraTS fold whose model never saw the patient;
  M1 = 5-fold ensemble when no fold saw the patient). For UCSD-PTGBM, fold membership comes from the BraTS 2024 IDs
  of the frozen clinical file (identifier columns A-B only). Examinations seen by every fold: independent mask only.
  Eligibility is set per patient (fold membership), so it applies to every examination of an eligible patient.
  Held-out UCSF-ALPTDG: 27 of 46 patients eligible, i.e. 54 of 92 examinations (visits 1 and 2 of each). UCSD-PTGBM:
  163 of 178 patients eligible, i.e. 163 of 178 examinations (one examination per patient in the frozen scan list).
- Independent mask: the amendment A model ("all" fold, final checkpoint, no TTA), every held-out UCSF-ALPTDG and
  UCSD-PTGBM examination. PDGM pair examinations (pre-operative): expert mask only.
- Conditions: the frozen g12.rq3masks.conditions (small ET 11-200 voxels, minimum automatic ET 11 voxels).
- Mask QC (addendum item 1): labels outside 0-4 or fewer than 100 lesion voxels. Phase A records the flags and uses
  every mask as produced; Phase B applies the exclusion (main) and the inclusion (sensitivity). The failure list and
  its SHA-256 are recorded by A4 before any label is read.

## 3. Inference

- Rule B (amendment B) with the frozen g12.detinf code; each instance builds the network inputs (npz) of every
  condition on its own disk with the same code (radiogenomics.preprocess.process, expert_only), written atomically.
- Each of the 15 fold models of each final model scores every condition; Phase B takes the mean of the 15. Multi-task:
  held-out UCSF-ALPTDG expert condition, visit 1 only (supplement item 4).
- Repeat floor: each fold model re-scores 12 conditions in reverse order (seeded choice); a difference above 0.01
  stops the run (determinism check). The maximum observed |difference| is recorded in the A4 record and reported in
  REPORT_FINAL.md, with the number of repeats and fold models. Expected: 0, as in development (amendment passes:
  1,440 repeats, maximum 0).

## 4. Radiomics

- Gate 0 code, environment and parameter file (g0.extract.one), unchanged. Condition masks are in unified labels,
  so every condition uses the UCSF-ALPTDG settings (identity label map; brain mask = non-zero voxels of the four
  sequences).
- Held-out UCSF-ALPTDG expert condition and PDGM examinations: the Gate 0 LOCKED tables (read in Phase B only).
  Every other condition (automatic masks of the held-out set; all UCSD-PTGBM conditions, expert included): Phase A.

## 5. Running (L2)

- Main instance + 2 helpers, all gpu_1x_a100_sxm4, same frozen code; a helper without capacity does not start.
- Jobs are claimed with an atomic mkdir in a new claims folder. A job is marked DONE only after its folder is copied
  to amel-filesystem and every SHA-256 verified. If the owner of a claim has been silent for 75 min (more than the
  60-min stuck guard), the claim is taken over and the job restarts from the beginning. A failed job stops every
  instance.
- No time limit; the 60-min stuck-run guard only. Every instance copies its logs and terminates itself.

## 6. A4 and Phase B

- A4 (Mac, blind): checksums of every returned file; every examination of the frozen scan list present with 15
  fold-model predictions per model and condition; QC failure list; maximum repeat difference (section 3). All are
  recorded in DECISIONS_LOG.md.
- Phase B refuses to start unless the A4 record matches the PHASE_A folder. It writes a once-only marker before
  reading any label: no re-run.
- PDGM 1p/19q (supplement item 2): probabilities computed for every PDGM held-out patient, then listed for the
  IDH-mutant patients only.
- 95% confidence intervals (decision of the investigator, 11 Dec 2026). All are percentile intervals (2.5 and 97.5)
  over 2,000 bootstrap resamples of patients.
  - Rows 8 (PDGM held-out, RQ1) and 10 (PDGM 1p/19q, exploratory): the Gate 0 bootstrap (g0.stats.boot_idx; a
    resample without both classes is redrawn) with the Gate 0 seed 0 (gate0.yaml `seed: 0`). The RQ1 difference
    uses g0.gate0.rq1 with the same seed. Check of the row 10 code path: re-run on the development UCSF-ALPTDG
    1p/19q analysis, it gives the Gate 0 REPORT_2 values exactly (97 patients; age only 0.795 (0.702 to 0.881);
    radiomics + age 0.748 (0.646 to 0.841)).
  - Every other row: resampling within each IDH class (class sizes kept; g12.stats.boot_idx), seed 2026.
