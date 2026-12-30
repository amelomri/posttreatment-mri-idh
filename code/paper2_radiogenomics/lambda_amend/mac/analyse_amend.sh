#!/usr/bin/env bash
# Mac analysis of the amendment (development patients only), after the deterministic re-inference (B) has been fetched
# by results_amend.sh:   bash analyse_amend.sh <pass c run folder> [<nnU-Net run folder> <pass d run folder>]
#   1. thresholds: Youden on the deterministic out-of-fold predictions (mac/thresholds_det.py)
#   2. radiomics on the independent-model masks (amend_mac.py rq3rad, S6_SOURCE=indep; Gate 0 code and environment).
#      Radiomics on the eligible-fold masks are unaffected by B: the stage-6 file is reused unchanged
#   3. C, D, E, K-c, J with the TRUE development labels (mac/amend_analyses.py)
#   4. execution summary draft for section I (mac/execution_summary.py) + SHA-256 of every output
# Steps skip what is already done. No Lambda, no held-out or external file.
# Code test only: AMEND_SHUFFLED=<seed> permutes the labels in steps 1 and 3 (outputs marked SHUFFLED_TEST).
set -uo pipefail
source "$(dirname "$0")/../config.sh"
RUN="${1:?pass c run folder}"; NN="${2:-}"; RUNI="${3:-}"
DET="$RUN/jobs/post__detinf"; DETI=""
[[ -f "$DET/DONE" ]] || { echo "no finished deterministic re-inference (eligible-fold pass) in $DET"; exit 1; }
if [[ -n "$NN" ]]; then
  DETI="${RUNI:?pass d run folder needed with the nnU-Net run}/jobs/post__detinf"
  [[ -f "$DETI/DONE" ]] || { echo "no finished deterministic re-inference (independent pass) in $DETI"; exit 1; }
fi
G0K="$PROJECT_LOCAL/lambda_gate0"; G0RUN=~/paper2_gate0_lambda/gate0v6_20261129_1213; S6=~/paper2_stage6_results/FINAL
FINAL="${S6_FINAL:-$MAC_RESULTS/FINAL}"
export G0_BASE=~/paper2_gate0_bundle G0_RUN="$G0RUN" G0_PROJECT="$PROJECT_LOCAL" G0_JOBS=8 OMP_NUM_THREADS=1 \
       PYTHONPATH="$G0K:$KIT_LOCAL:$KIT_LOCAL/mac" G12_INPUTS="$BUNDLE/inputs" S6_FINAL="$FINAL"
PY=~/venvs/gate0/bin/python
[[ -f ~/paper2_gate0_bundle/data/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz ]] || { echo "ALPTDG images not readable (encrypted disk mounted?)"; exit 1; }
mkdir -p "$FINAL"; LOG="$FINAL/analysis.log"
say() { echo "$(date '+%T') $*"; }
run() { local n="$1"; shift; say "$n"; "$@" >> "$LOG" 2>&1 && say "  $n done" || { say "  $n FAILED (see $LOG)"; exit 1; }; }

SH=(); [[ -n "${AMEND_SHUFFLED:-}" ]] && { SH=(--shuffled-labels "$AMEND_SHUFFLED"); say "CODE TEST WITH SHUFFLED LABELS"; }
[[ -f "$FINAL/final_thresholds_deterministic.json" || -n "${AMEND_SHUFFLED:-}" ]] || \
  run "1. thresholds from the deterministic predictions" "$PY" "$KIT_LOCAL/mac/thresholds_det.py" \
      --pred "$DET/detinf_predictions.csv" --previous "$S6/final_thresholds.json" --out "$FINAL"
[[ -n "${AMEND_SHUFFLED:-}" ]] && run "1. thresholds (shuffled labels)" "$PY" "$KIT_LOCAL/mac/thresholds_det.py" \
      --pred "$DET/detinf_predictions.csv" --previous "$S6/final_thresholds.json" --out "$FINAL" ${SH[@]+"${SH[@]}"}
RAD=("$S6/rq3_radiomics_predictions.csv"); ERR=("$DET/detinf_errors.csv"); DI=()
if [[ -n "$NN" ]]; then
  [[ -f "$NN/masks_indep/DONE_indep" ]] || { echo "independent masks not complete in $NN/masks_indep"; exit 1; }
  [[ -f "$FINAL/rq3_radiomics_predictions_indep.csv" ]] || \
    run "2. radiomics on the independent-model masks (about 1-2 h)" env S6_SOURCE=indep S6_INDEP_MASKS="$NN/masks_indep" \
        "$PY" "$KIT_LOCAL/mac/amend_mac.py" rq3rad --jobs 8
  RAD+=("$FINAL/rq3_radiomics_predictions_indep.csv"); ERR+=("$DETI/detinf_errors.csv"); DI=(--deep-indep "$DETI/detinf_predictions.csv")
fi
LBL="true labels"; [[ -n "${AMEND_SHUFFLED:-}" ]] && LBL="SHUFFLED labels, code test"
ABL=(); [[ -f "$DET/detinf_ablation.csv" ]] && ABL=(--ablation "$DET/detinf_ablation.csv")   # region ablation (2026-12-06)
run "3. analyses C, D, E, K-c, J ($LBL)" "$PY" "$KIT_LOCAL/mac/amend_analyses.py" --deep "$DET/detinf_predictions.csv" \
    ${DI[@]+"${DI[@]}"} --rad "${RAD[@]}" --errors "${ERR[@]}" --out "$FINAL" ${SH[@]+"${SH[@]}"} ${ABL[@]+"${ABL[@]}"}
run "4. execution summary draft (section I)" "$PY" "$KIT_LOCAL/mac/execution_summary.py" --det "$DET" --final "$FINAL" \
    ${NN:+--nnunet "$NN"} ${DETI:+--det-indep "$DETI"}
( cd "$FINAL" && find . -type f ! -name SHA256SUMS ! -name analysis.log ! -path './rq3_masks*' -print0 | sort -z \
  | xargs -0 shasum -a 256 > SHA256SUMS )
say "report: $FINAL/REPORT_AMEND_DEV.md; execution summary draft: $FINAL/EXECUTION_SUMMARY_DRAFT.md"
[[ -z "${AMEND_SHUFFLED:-}" ]] && \
  say "thresholds (SHA-256 to record in DECISIONS_LOG): $(shasum -a 256 "$FINAL/final_thresholds_deterministic.json" | cut -d' ' -f1)"
exit 0
