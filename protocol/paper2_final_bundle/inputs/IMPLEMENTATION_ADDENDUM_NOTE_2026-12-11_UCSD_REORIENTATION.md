# Implementation addendum, note 1 (11 Dec 2026): UCSD-PTGBM inputs re-oriented to LPS voxel order

This is a note to the implementation addendum of 11 Dec 2026, frozen with SHA-256
`6ab0d187152b20458a2cba276cd2694fe68bee54fa117e9e7550334bcf321926`.

- **Form.** The note is a separate dated file. The addendum itself is unchanged: its SHA-256 is written into the
  frozen code, so changing it would be a code change.
- **Where its SHA-256 is recorded:** in DECISIONS_LOG.md, and in the final lock through the label-free inputs
  (SHA256SUMS_inputs).
- **Report.** It is attached by hand to the REPORT_FINAL.md appendix.
- **Approval.** The investigator approved it on 11 Dec 2026 (option 1).
- **Blinding.** Written without any IDH or other molecular label being read. Only images and expert masks were used.
  The UCSD clinical table was read for columns A–B only (ID, BraTS ID) in the L1 ID check.

## 1. Finding (L1 format check, 11 Dec 2026)

**L1 passed.**
- Run: L1_20261211_1534.
- Packages:
  - images_segmentations: 4,047 files, SHA-256 `14a0840a2e3f4e8929b48cb694d781668ebe5f3b677a4b769c58fd1a4a2de8e2`;
  - brats_gli2024_test: 1,322 files, SHA-256 `15a248a9ec0d62f4c6f77c8919ca4b9eb196bedaf6a8e6c23f8e29916763f8b0`.
- ID check: all 243 time points and all 178 patients were covered.

**These points fit the frozen code as it is:**
- **File names:**
  - T1pre → t1n;
  - T1post → t1c;
  - T2 → t2w;
  - FLAIR → t2f;
  - BraTS_tumor_seg → expert mask.
- **Labels:** BraTS 2024 labels, label map 1:1,2:2,3:3,4:4, as for UCSF-ALPTDG. No expert mask is empty.
- **Grid:** images and masks share one grid.

**The problem.** The images are stored in ILA voxel order (MNI, 256³, 1 mm).
- The nnU-Net models were trained in LPS voxel order, like UCSF-ALPTDG.
- radiogenomics.nnunet_masks.write_inputs re-orients only when the four sequences are on different grids, so the
  UCSD arrays would have reached nnU-Net with the axes swapped.
- Affected: the UCSD automatic masks.
- Not affected: the expert-mask analyses and every UCSF-ALPTDG and PDGM result.
- Stop note: L1_FORMAT_STOP_2026-12-11.md, SHA-256
  `07581589349b1fb273122d5309ae5b3879824ab2283ed09be6d1c3b3e7deb0a1`.

## 2. Decision (investigator, 11 Dec 2026: option 1)

The UCSD inputs are copied into LPS voxel order, and the frozen code (d301ce02…) is unchanged. The conditions are:

- **What is copied:** the 5 files of each first examination (t1n, t1c, t2w, t2f, expert mask).
- **How:** axis swap and flip only, with no interpolation and no change to any voxel value.
- **Originals:** untouched and read-only.
- **Record:** for every file, the SHA-256 of source and copy. It is verified that voxel values and physical
  positions are identical, and that the copies have the same voxel order (LPS) as the UCSF-ALPTDG development files.
- **Scope:** images and expert masks only; no label, no model.
- **Documentation:** this note. The re-orientation record goes into the final lock and into DECISIONS_LOG.md.

## 3. Procedure (L1R; kit ~/paper2_radiogenomics/lambda_L1R)

- **Kit.** Its checksum file SHA256SUMS_kit has SHA-256
  `fdfaa8b97e77035f3f34b513bd9a49bd180e9c6b874dc814d2e1560e3118e7de`.
- **Launch.** The investigator launched it.
- **Synthetic check on the Mac** (approved), with generated data only:
  - 35 of 35 checks of the run and 9 of 9 checks of the Mac post-run helper passed;
  - it found one bug before launch: the source scaling check read the header, where nibabel always reports no
    scaling after loading a file. The check now reads the data proxy.
- **On the instance**, for the 890 files (178 first examinations × 5):
  - **Source checks.** The source must be read-only, its SHA-256 must equal the L1 manifest, and its header must be
    ILA, 256³, with no intensity scaling.
  - **Copy.** nibabel 5.3.2 `as_reoriented` to LPS, keeping the qform and sform codes. The copies are in
    `paper2/final/ucsd_ptgbm/lps/<scan_id>/` with the same file names.
  - **Verification, independent of nibabel's re-orientation code:**
    - inv(A_source) @ A_copy is a signed permutation with an in-bounds integer translation;
    - the source array, transposed and flipped accordingly, equals the copy array exactly: same data type, scaled
      and unscaled values.
  - **Development voxel order.** The headers of the 1,900 UCSF-ALPTDG development files (380 examinations, paths from
    the frozen amendment input dev_scans.csv) were read.
  - **Final checks.** Sources and copies were hashed again, and the copies were made read-only.

## 4. Result (run L1R_20261211_1845, gpu_1x_a10, about 0.15 h, about USD 0.20)

**PASS.** For all 890 of 890 files:
- the copy was written and verified;
- the source SHA-256 equals L1, both before and after the run;
- the source is read-only and in ILA voxel order;
- the copy is in LPS voxel order;
- physical positions are identical;
- voxel values are identical;
- the data type is unchanged (float32 712, uint16 178);
- qform and sform codes are 1/1.

No other file is in lps/.

The UCSF-ALPTDG development files are all in LPS voxel order (1,900 of 1,900), 240 × 240 × 155 at 1 mm.

| file | SHA-256 |
|---|---|
| REORIENT_RECORD.tsv (one row per file; in the inputs as ucsd_reorient_record.tsv) | `898661e8308d953042e2f6a41b71727d20ceedb0706b4885a622ae6f0b1ac0ef` |
| REORIENT_REPORT.md (in the inputs as ucsd_reorient_report.md) | `ded165b1538a9530fe138e16709466e7c2a6356b02ae53b2c21a32879f55e0da` |
| REORIENT_SUMMARY.json | `df131d11988e32ca5130a3a1735a27afed82f6e53aa461bc21ffba291ba17c64` |
| ALPTDG_DEV_HEADERS.tsv | `3e1d3b507e16e53a55cd1af34af52d739a66c474633644f773b92ba648e33bfd` |
| UCSD paths file ucsd_paths_lps.csv (input of prepare_final_bundle.py) | `49e904d3c1fae1ba6031515a7f5dd87c780f008de16c1b623f3a7e993b1f05d2` |

## 5. Effect on the final evaluation

**What changes.** In final_scans.csv, the 178 UCSD-PTGBM examinations point to the LPS copies, with label map
1:1,2:2,3:3,4:4.

**What does not change:**
- the code and the frozen addendum;
- the examinations, eligibility, models and thresholds;
- the analyses and their order.

**Safety check before Phase B** (investigator, 11 Dec 2026; no code change):
- **What is read.** At the A4 record, PHASE_A/mask_qc.csv (dice_whole_vs_expert) is read on the Mac. These are
  segmentations, not labels, so blinding is not affected.
- **What is reported.** The median (IQR) whole-lesion Dice of the automatic masks against the expert masks is sent
  with the A4 record, per cohort (held-out UCSF-ALPTDG, UCSD-PTGBM) and per mask source (eligible-fold,
  independent).
- **Comparison.** It is set next to the development values: 0.93 for the fold models and 0.91 for the independent
  model.
- **Decision.** Phase B does not start until the investigator has seen it. A UCSD value far below development stops
  the evaluation before Phase B.
