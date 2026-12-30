# Note to the implementation addendum of 11 December 2026: A0 step 5 reference read exactly (18 December 2026)

This note accompanies IMPLEMENTATION_ADDENDUM_2026-12-11.md (SHA-256 `6ab0d187…`), which is **unchanged**. It
changes no rule. Section 1, item 5 of the addendum stays as written: arm A, arm C, robust and imaging-only "every
probability (p_mut, p0, p1, p2) must equal pass c exactly (difference 0)".

## What happened

- L2 run final_20261218_2003 stopped at A0 step 5: "max |difference| vs pass c = 1.11e-16 (required 0.0)".
  No held-out or external file was read (A0 runs before Phase A).
- The A100 had reproduced pass c bit for bit. All 912 fresh values (228 predictions x p_mut, p0, p1, p2) equal pass
  c's values exactly (difference 0). They are float32 numbers, as in pass c.
- The difference came from the frozen reference file inputs_final/a0_reference.csv, which did not hold pass c's
  exact values:
  - mac/prepare_final_bundle.py (11 Dec, line 143) read pass c's detinf_predictions.csv with pandas' default CSV
    parser, which is not exactly rounded (errors up to 2^-53 = 1.11e-16), and wrote those values to the reference;
  - 523 of the 912 reference values differed from pass c by up to 2^-53;
  - fin/a0.py (line 90) read the reference with the same default parser.
- The Mac rehearsal does not test exactness (stand-in models on the CPU), so this was not seen before the A100.

## The correction (implementation only)

1. fin/a0.py line 90 reads the reference exactly:
   `ref = pd.read_csv(inputs() / "a0_reference.csv", float_precision="round_trip")`
2. inputs_final/a0_reference.csv holds pass c's exact values:
   - rebuilt from the same pass c file (SHA-256 `600514f5…`, the file of the frozen thresholds 731286b4), read
     exactly; same 228 rows, same order, same non-probability columns;
   - old SHA-256 `18716c114461bfe9298378af614b758cc3a4260c4d67e8f1cebba34f269cd163`,
     new SHA-256 `f03a02a9285ae614a89e466bdd61329c9d60582aa559cb8c4105111e65e22d2e`;
   - 912/912 values equal pass c bit for bit.
3. Kit code SHA-256 (fin.common.code_sha256): `d301ce02…` becomes
   `0777a8da5a273d499376e23c813962ea44e4be7bf2b11e9fbae8dc2c28648784`.
   A new final lock records the new code and inputs; the lock of 11 Dec (`d66d4cd5…`) is kept, renamed.

## Checked on the Mac before the re-freeze (real files)

- A0 step 5 with run final_20261218_2003's real A100 values: new code + new reference: max |difference| 0,
  0 of 228 predictions differ (PASS). Each change alone: 1.11e-16 (FAIL), as on the A100.
- Multi-task: 0.000203 (<= 0.02), PASS. Step 6 (radiomics environment): PASS, max relative difference 2.06e-14.

## Unchanged

The rule (difference 0), the A0 steps and their tolerances, the models and checkpoints, the thresholds
(`731286b4`), the amendment lock (`507f14b8…`), fs_allowed.json, the split, every other input, Phase A and
Phase B. No decision can change: the A0 predictions closest to a frozen threshold are 0.22 away from it.
