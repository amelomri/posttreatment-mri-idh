# Note to the implementation addendum of 11 December 2026: Phase B voxel counts written "13.0", and the one documented Phase B re-run (19 December 2026)

This note accompanies IMPLEMENTATION_ADDENDUM_2026-12-11.md (SHA-256 `6ab0d187…`), which is **unchanged**. It
changes no analysis, model, threshold or rule. It adds the one re-run of Phase B that the crash below requires.
The re-run was approved by the investigator on 19 December 2026.

## What happened

- Run final_20261218_2210 completed Phase A on 19 December 2026 at 01:04 CET. The A4 record (DECISIONS_LOG.md, 01:20)
  hashes PHASE_A: SHA256SUMS `39f697fe57da61a0512129228e92e904172ce2e1713c2b59891ac801dbe62dc5`.
- Phase B started at 01:27:59 CET:
  - once-only marker ~/paper2_final_results/PHASE_B_STARTED, SHA-256
    `6b7344978567043bee7ad17a2418aab0841c3fa927edf9896d32920d3eea9129`;
  - output folder ~/paper2_final_results/FINAL_final_20261218_2210.
  The labels were read after the marker, as designed.
- About 11 minutes later, Phase B stopped in the first "attributable effects" block (row 12, held-out UCSF-ALPTDG):
  `phaseb_lib.py` line 237, component_voxels: `ValueError: invalid literal for int() with base 10: '13.0'`.
  REPORT_FINAL.md was not written.
- Before the crash, Phase B had written 6 files into the output folder:

  | file | SHA-256 |
  |---|---|
  | pairs_heldout.csv | `b835cb4dc192dd5e2d8c64eae124c2d6c2fe083f3df3d107c16d3d74f0841fec` |
  | pdgm_codel_heldout_probabilities.csv | `a90eddffaaa678abf74dd22e70db66d9573093b09c9130c9fea7f808f036d77e` |
  | pdgm_codel_heldout_probabilities_all.csv | `a85f698fe918215047172fd39aca0eb902b7ddb19f3a182e9fbed05f2982a9cf` |
  | predictions_all_conditions.csv | `d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e` |
  | primary.csv | `fffc20c8f0154325b355b9fd58803935b11d915620be4d0f66743928e4a35e65` |
  | rq1.csv | `fb36d58d416b940f5c40e122a1321700c7eebdb935d4aa8b1c111a323e92ea69` |

  The console log ~/paper2_final_results/phase_b_final_20261218_2210.console.log has SHA-256
  `a02fc71b50992f31b63d4b36e9084fd18147dd031c6f477e4b4ad8f02401012c`. These files, the marker and the console log
  are kept unchanged.

## Cause: a formatting artefact, not a value change

- PHASE_A/mask_components.csv, column `false_voxels`, holds the voxel counts of the false-ET components of a mask:
  one integer, or several joined by ";". In 6 cells, all UCSD-PTGBM, the count is written `x.0`. Each of the 6 equals
  its condition job's integer exactly (cond__ucsd__0/errors_cond__ucsd__0.csv); the other 481 rows equal their job
  rows. No other column of PHASE_A has this pattern.
- In job cond__ucsd__0, `false_voxels` holds only single integers (no ";" list) and empty cells, so pandas reads the
  column as float. Phase A's merge step, fin/gather.py line 36, reads each job file with pandas, joins them and
  writes the result. This wrote those integers back as `x.0`. The job files contain no decimals.
- Phase A and PHASE_A are complete, verified and recorded (A4), so they are not changed. Phase B reads the file as it
  is.

## The correction (Phase B code on the Mac only)

1. `mac/phaseb_lib.py`: the new function voxel_count() reads each voxel count. It accepts "13" or "13.0" and returns
   13. Any value that is not a whole, non-negative number stops Phase B with a message.
   File SHA-256 `869639650db183c3…` becomes `6c726fc9696b076074fbad612be499d17e943ad9217d55be876a0c534c07dea5`.
2. `mac/phase_b.py` gets the new option `--rerun-after-crash <SHA-256 of PHASE_B_STARTED>`. Without it, Phase B
   behaves as before. With it, Phase B starts only if every condition below holds:
   - PHASE_B_STARTED exists and has exactly the given SHA-256;
   - DECISIONS_LOG.md contains the line
     `Phase B re-run approved: marker 6b7344978567043bee7ad17a2418aab0841c3fa927edf9896d32920d3eea9129`;
   - `--phase-a` is the folder recorded in the first marker, and its checksums and its A4 record are verified again;
   - no re-run has started before: the option writes its own once-only marker,
     ~/paper2_final_results/PHASE_B_RERUN_STARTED, and leaves PHASE_B_STARTED as it is.

   An existing `--out` folder is refused before any marker is written.
   File SHA-256 `93e12448faedffc5…` becomes `ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954`.
3. Kit code SHA-256 (fin.common.code_sha256) `0777a8da…` becomes
   `5af4cd830a0f19f9b8f1eaa4148b0897f927a2b71168584c737c5bd610259af8`.
   - A new final lock records the new code and inputs. The lock of 18 December (`ec53fc5f…`), under which Phase A
     ran, is kept, renamed.
   - The Phase A code (fin/, remote/, configs/) is unchanged.
   - Work folder: ~/paper2_final_prelaunch/PHASE_B_FIX_20261219/ (diffs, code before/after, tests, logs).

## The re-run (once)

- The investigator runs it once:
  - output into a new folder, ~/paper2_final_results/FINAL_final_20261218_2210_rerun1;
  - console log ~/paper2_final_results/phase_b_final_20261218_2210_rerun1.console.log;
  - same PHASE_A, same frozen inputs.
- Afterwards, the 6 files written before the crash must be byte-identical in the new folder (SHA-256 above). If any
  differs, stop and report to the reviewer; the re-run's results are not used until decided.
- If the re-run stops again, stop and ask. A further re-run needs a new dated note.
- REPORT_FINAL.md of the re-run is the final report. This note and the first, incomplete output are reported with it.

## Tests on the Mac before the re-freeze (development stand-in; no held-out label)

All on a copy of the development stand-in of the full rehearsal, with every single voxel count rewritten as `x.0`
(152 cells), which reproduces the defect:
- **Frozen code:** stops at the same line with the same error. Its 6 pre-crash files are byte-identical to the
  rehearsal's, so the outputs repeat byte for byte across runs.
- **Corrected code:**
  - runs end to end through all 16 sections, and the independent cross-checks all pass;
  - 16 of its 17 output files are byte-identical to the 18 Dec rehearsal report (frozen code, clean stand-in);
    REPORT_FINAL.md differs only in its date line and its PHASE_A path/checksum line.
- **Unit tests, 23/23:**
  - the parser, and on the real label-free mask_components.csv: the frozen parser fails as in the crash, the
    corrected one completes and parses every other cell exactly as before;
  - every refusal of the re-run option, and the first marker left byte-identical.
- **Full rehearsal (rehearsal_all.sh) of the corrected code:** ALL PASSED. The record is in DECISIONS_LOG.md.

## Unchanged

- The implementation addendum (`6ab0d187…`), the operational specifications of 10 and 11 December, the analyses and
  their order, and the QC rule (addendum item 1).
- The thresholds (`731286b4`), the models, checkpoints and second-stage models, the split, every other input.
- PHASE_A (`39f697fe…`), the A4 record, the Dice note, the Phase A code, the amendment and its lock, the protocol.
