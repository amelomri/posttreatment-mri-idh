#!/usr/bin/env bash
# Local end-to-end test of the pipeline on fake data, on the Mac (CPU). Never touches Lambda. See tests/local/README.md.
#   bash tests/local/run_local_test.sh [test_folder]          default test folder: ~/paper2_local_test
#   FROM=5_check bash tests/local/run_local_test.sh            resume at a step after a fix (earlier steps skipped)
# Every step's output goes to <test_folder>/logs/<step>.log; the script stops at the first failing step.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
T="${1:-$HOME/paper2_local_test}"
PY="${PY:-$HOME/venvs/paper2_local/bin/python}"
JOBS="${JOBS:-6}"
ZIP="${ALPTDG_ZIP:-$HOME/Downloads/UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip}"   # the real download (optional, only read)
export PAPER2_CONFIG_DIR="$T/configs" PYTHONPATH="$HERE/src"
cd "$HERE"
[[ -x "$PY" ]] || { echo "no test environment at $PY (tests/local/README.md, 'Environment')"; exit 1; }
# macOS only: XGBoost's wheel needs libomp.dylib (not on this Mac); PyTorch ships one. Not needed on Linux/Lambda.
[[ "$(uname)" == "Darwin" ]] && export DYLD_FALLBACK_LIBRARY_PATH="$("$PY" -c "import os, torch; print(os.path.dirname(torch.__file__) + '/lib')")"
mkdir -p "$T/logs"
N=0
FROM="${FROM:-}"   # FROM=<step name>: skip the steps before it (their outputs must already be in the test folder)
step() {  # step <name> <command...>: run, log, stop on failure
  local name=$1; shift; local t0=$SECONDS; N=$((N + 1))
  if [[ -n "$FROM" ]]; then
    if [[ "$name" == "$FROM" ]]; then FROM=""; else printf "SKIP %2d %s\n" $N "$name"; return 0; fi
  fi
  if "$@" > "$T/logs/$name.log" 2>&1; then printf "PASS %2d %-34s %5ss\n" $N "$name" $((SECONDS - t0))
  else printf "FAIL %2d %-34s (log: %s)\n" $N "$name" "$T/logs/$name.log"; tail -30 "$T/logs/$name.log"; exit 1; fi
}
must_fail() { ! "$@"; }
check() { "$PY" tests/local/checks.py "$T" "$@"; }

echo "local test in $T (Python: $PY)"
step env_imports        "$PY" -c "import torch, nnunetv2, radiomics, SimpleITK, monai, xgboost, numpy; print(torch.__version__, numpy.__version__)"
REAL=()
if [[ -f "$ZIP" ]]; then   # one real patient (PID0002, both time points) from the zip goes into the fake cohort
  step real_patient     bash -c "rm -rf '$T/real_alptdg' && mkdir -p '$T/real_alptdg' && unzip -q -o '$ZIP' 'PID0002/*' -d '$T/real_alptdg'"
  REAL=(--real-alptdg "$T/real_alptdg/PID0002")
else echo "(no ALPTDG zip at $ZIP: all ALPTDG scans fake, real-name check skipped)"; fi
step fake_data          "$PY" tests/local/make_fake_data.py "$T" ${REAL[@]+"${REAL[@]}"}
step 2_manifest         "$PY" -m radiogenomics.cohorts
step 2_check            check manifest
# step 3 (scripts/03_splits.sh): BraTS scan matching + duplicate audit BEFORE the split, then split + split audit
step 3_brats_match      "$PY" -m radiogenomics.brats_overlap --brats-labels "$T/brats_labels" --jobs "$JOBS"
step 3_dups             "$PY" -m radiogenomics.audit dups --jobs "$JOBS"
step 3_dups_check       check dups
step 3_splits           "$PY" -m radiogenomics.splits
step 3_frozen           must_fail "$PY" -m radiogenomics.splits
step 3_check            check splits
step 3_audit_splits     "$PY" -m radiogenomics.audit splits
step 3_splits_real_size "$PY" tests/local/check_splits_scale.py "$T"
[[ -f "$ZIP" ]] && step 3_real_names "$PY" tests/local/check_real_names.py "$T" "$ZIP"
step 4_fake_masks       "$PY" tests/local/make_fake_data.py "$T" --fake-masks
step 4_nnunet_real      "$PY" -m radiogenomics.nnunet_masks
step 4_check            check masks
# step 5 (scripts/05_preprocess.sh)
step 5_provenance       "$PY" -m radiogenomics.brats_overlap --brats-labels "$T/brats_labels" --jobs "$JOBS"
step 5_audit_provenance "$PY" -m radiogenomics.audit provenance
step 5_preprocess       "$PY" -m radiogenomics.preprocess --jobs "$JOBS"
step 5_error_analysis   "$PY" -m radiogenomics.error_analysis
step 5_audit_images     "$PY" -m radiogenomics.audit images --jobs "$JOBS"
step 5_check            check cache
step 5_data_checks      "$PY" -m radiogenomics.data_checks
step 5_data_checks_ok   bash -c "grep -q 'confirmed' '$T/work/audit/data_checks.md' && ! grep -q 'FAILED' '$T/work/audit/data_checks.md'"
# step 6 (scripts/06_features.sh): expert (Gate 0) and OOF masks (RQ3, Lambda)
step 6_features         env PY="$PY" JOBS="$JOBS" MASKS="expert OOF" bash scripts/06_features.sh
# step 7 = Gate 0 (scripts/07_classical.sh, the real script: CV only, several models at a time, then the report)
step 7_gate0            env PY="$PY" PAR=3 CLASSICAL_THREADS=2 bash scripts/07_classical.sh
step 7_rq3              env PY="$PY" PAR=3 CLASSICAL_THREADS=2 RQ3=1 bash scripts/07_classical.sh
step 7_check            check gate0
step 7_heldout_locked   must_fail "$PY" -m radiogenomics.classical --setting E2 --features volumetric_expert --model logreg --heldout
step 7_no_treatment_inputs must_fail "$PY" -c "from radiogenomics.clinical import check_inputs; check_inputs(['age', 'days_scan1_to_rt'])"
# step 8: smoke run, every variant once, E1 (needed by step 9), then Phase 1 = Gates 1 and 2 with the real script
step 8_smoke            "$PY" -m radiogenomics.train --setting E2 --variant proposed --fold 0 --seed 0 --epochs 2 --limit 16
step 8_smoke_resume     "$PY" -m radiogenomics.train --setting E2 --variant proposed --fold 0 --seed 0 --epochs 3 --limit 16 --resume
step 8_check_resume     check resume
for V in proposed abl1_no_region_tokens abl2_no_absent_token abl3_no_supcon abl4_no_agreement \
         abl5_expert_masks_only abl6_random_encoder abl7_no_age B3_resnet18 B4_multitask; do
  step "8_variant_$V"   "$PY" -m radiogenomics.train --setting E2 --variant $V --fold 1 --seed 0 --limit 16
done
for F in 0 1 2 3 4; do                            # E3, E4 use the E5, E1 models (experiments.yaml model_from)
  step "8_E1_fold$F"    "$PY" -m radiogenomics.train --setting E1 --variant proposed --fold $F --seed 0
  step "8_E5_fold$F"    "$PY" -m radiogenomics.train --setting E5 --variant proposed --fold $F --seed 0
done
step 8_phase1           env PY="$PY" PARALLEL=2 bash scripts/08_deep.sh
step 8_phase1_check     bash -c "[[ \$(grep -c ' done ' '$T/logs/8_phase1.log') == 15 ]] && ! grep -q FAILED '$T/logs/8_phase1.log' && grep -q 'PHASE 1 DONE' '$T/logs/8_phase1.log'"
step 8_deep_val         check deep_val
step 8_phase1_report    check phase1
printf "E2 abl3_no_supcon 0\n" > "$T/grid_test.txt"   # PHASE=2 skips finished runs (no retraining)
step 8_phase2_skips     env GRID="$T/grid_test.txt" PHASE=2 PY="$PY" bash scripts/08_deep.sh
step 8_phase2_check     bash -c "for k in 0 1 2 3 4; do [[ \$(wc -l < '$T/work/runs/E2/abl3_no_supcon/fold\${k}_seed0/log.csv') == 2 ]] || exit 1; done"
step 8_retrain_blocked  must_fail "$PY" -m radiogenomics.train --setting E3 --variant proposed --fold 0 --seed 0
step 8_check_128        "$PY" tests/local/checks.py "$T" models128
# step 9: the held-out set is locked until scripts/09 opens it
step 9_heldout_locked   must_fail "$PY" -m radiogenomics.predict --setting E2 --variant proposed --seed 0
for S in E1 E2 E3 E4 E5 E6; do
  step "9_predict_$S"   env PAPER2_UNLOCK_HELDOUT=1 "$PY" -m radiogenomics.predict --setting $S --variant proposed --seed 0
done
step 9_classical_heldout env PAPER2_UNLOCK_HELDOUT=1 HELDOUT=1 PY="$PY" bash scripts/07_classical.sh
step 9_evaluate         "$PY" -m radiogenomics.evaluate
step 9_check            check tables
step 9_freeze           "$PY" -m radiogenomics.freeze --masks
step 9_freeze_verify    "$PY" -m radiogenomics.freeze --verify
echo "ALL STEPS PASSED. Outputs in $T/work, logs in $T/logs"
