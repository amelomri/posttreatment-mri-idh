#!/bin/bash
# Part 0 (post hoc treatment strata, 20 Dec 2026): SHA-256 of every file the analysis reads, against frozen values.
# Read-only: hashes and the frozen lock check only. Writes nothing outside this folder (its own log, via tee).
set -u
H=$HOME
N=0; F=0
chk() {  # name, file, expected full SHA-256, source of the expected value
  local got; got=$(shasum -a 256 "$2" 2>/dev/null | cut -d' ' -f1)
  N=$((N+1))
  if [ "$got" = "$3" ]; then echo "MATCH     $1  ${got}  (expected from: $4)"
  else echo "MISMATCH  $1  got ${got:-missing}  expected $3  (from: $4)"; F=$((F+1)); fi
}
G0=$H/paper2_gate0_lambda/gate0v6_20261129_1213/outputs
g0sum() { grep -F "  ./$1" "$G0/SHA256SUMS" | cut -d' ' -f1; }
PA=$H/paper2_final_results/L2/final_20261218_2210/shared/PHASE_A
RR=$H/paper2_final_results/FINAL_final_20261218_2210_rerun1
echo "# Part 0 input check, $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "## frozen items named in the task"
chk "final lock final_lock.json" $H/paper2_final_bundle/inputs/final_lock.json \
    941d36c32a4e0e1bfc7f19d703fcd66455e9c8ebd7f93a134c4363c3cac49e03 "DECISIONS_LOG 2026-12-19 03:35"
chk "PHASE_A/SHA256SUMS" $PA/SHA256SUMS \
    39f697fe57da61a0512129228e92e904172ce2e1713c2b59891ac801dbe62dc5 "A4 record, DECISIONS_LOG 2026-12-19 01:20"
chk "REPORT_FINAL.md (re-run)" $RR/REPORT_FINAL.md \
    2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d "DECISIONS_LOG 2026-12-19 10:05"
echo "## evaluation code (fin.lock --verify computes the kit code SHA-256 and checks it against the lock)"
OUT=$(cd $H && PYTHONDONTWRITEBYTECODE=1 FIN_INPUTS=$H/paper2_final_bundle/inputs FIN_KIT=$H/paper2_radiogenomics/lambda_final \
      FIN_G0_KIT=$H/paper2_radiogenomics/lambda_gate0 PYTHONPATH=$H/paper2_radiogenomics/lambda_final:$H/paper2_radiogenomics/lambda_amend \
      $H/venvs/gate12/bin/python -B -m fin.lock --verify 2>&1); RC=$?
echo "$OUT"; N=$((N+1))
if [ $RC -eq 0 ] && echo "$OUT" | grep -q "5af4cd83"; then echo "MATCH     fin.lock --verify OK, code 5af4cd83…"; else echo "MISMATCH  fin.lock --verify (exit $RC)"; F=$((F+1)); fi
echo "## PHASE_A files against PHASE_A/SHA256SUMS"
(cd $PA && shasum -a 256 -c SHA256SUMS) ; RC=$?; N=$((N+1)); [ $RC -eq 0 ] || F=$((F+1))
echo "## prediction, label and strata files read by the analysis"
chk "held-out + UCSD predictions predictions_all_conditions.csv (re-run)" $RR/predictions_all_conditions.csv \
    d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e "DECISIONS_LOG 2026-12-19 03:35 and 10:05"
chk "development arm A, pass c detinf_predictions.csv" $H/paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv \
    600514f52cec877edc94d12d5c88841457290f17da8457f0f3343e5202dcb0a3 "second_stage_models.json (frozen 10 Dec)"
chk "development radiomics/volumes/age OOF gate0_oof_alptdg.csv" $H/paper2_amend_bundle/inputs/gate0_oof_alptdg.csv \
    c15fb63f90ef3fb7ce690542efc5ffe12fe697c2b07ef618c97cdcba5b418db4 "amend SHA256SUMS_inputs; DECISIONS_LOG 2026-12-11 23:05"
chk "development labels labels_dev.csv" $H/paper2_amend_bundle/inputs/labels_dev.csv \
    6d7fd83858074a051fae200eb01e4c8b2fbbb3a4dd2e7006ced9799fefa372cb "second_stage_models.json; amend SHA256SUMS_inputs"
chk "development strata strata_dev.parquet" $G0/tables/strata_dev.parquet "$(g0sum tables/strata_dev.parquet)" "Gate 0 outputs/SHA256SUMS"
chk "held-out strata LOCKED_heldout_strata.parquet" $G0/tables/LOCKED_heldout_strata.parquet "$(g0sum tables/LOCKED_heldout_strata.parquet)" "Gate 0 outputs/SHA256SUMS"
chk "held-out labels split/v2/patients.csv" $G0/split/v2/patients.csv "$(g0sum split/v2/patients.csv)" "Gate 0 outputs/SHA256SUMS"
chk "split manifest split/v2/manifest.csv" $G0/split/v2/manifest.csv "$(g0sum split/v2/manifest.csv)" "Gate 0 outputs/SHA256SUMS"
chk "UCSD labels ucsd_patients_appendix_b.csv" $H/paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv \
    3ea1a64af9e05e364011b9558542257ec30a73e498f125a5497b43a39a75b51c "lambda_L1R/lists/LISTS_PROVENANCE.json (11 Dec)"
chk "UCSD clinical table (frozen copy)" $H/paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx \
    bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d "DECISIONS_LOG 2026-12-11 07:15"
echo "## result: $((N-F)) of $N checks match"
[ $F -eq 0 ] && echo "ALL MATCH" || echo "MISMATCH FOUND: STOP"
