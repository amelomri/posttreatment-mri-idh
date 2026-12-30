#!/usr/bin/env bash
# FINAL EVALUATION, Phase A (blind), ON ONE INSTANCE (main or helper), started detached in tmux by mac/go_final.sh.
# Reads no IDH or molecular label. Same frozen code on every instance (uploaded once to final/L2/code; the final lock
# and the amendment lock are verified by A0 on every instance).
#   1. environments: the amendment venv (torch 2.7.0, pinned; frozen lambda_amend/remote/setup_env.sh) and the Gate 0
#      venv (PyRadiomics 3.1.0; frozen lambda_gate0/remote/setup_env.sh)
#   2. nnU-Net fold checkpoints linked (SHA-256 checked by A0)
#   3. A0 gate (fin.a0): any failure stops THIS instance before any held-out or external file is read
#   4. claim loop (fin.runner): masks, conditions, inference, radiomics; the main instance also gathers PHASE_A
#   5. final copy (checksums), the main instance waits for the Mac copy (<= 30 min), self-termination
# Stuck-run guard (guard_final.sh): 60 min without progress, or STOP -> stop, copy, terminate. No time limit.
#   bash run_final.sh <RUN_ID> <main|helper> <worker id>
# Rehearsal on the Mac: FIN_DRY_TERMINATE=1, FIN_SKIP_SETUP=1 + FIN_PY + FIN_G0_PY, FIN_FS (replaces ~/amel-filesystem).
set -uo pipefail
RUN_ID="${1:?run id}"; ROLE="${2:?main|helper}"; WID="${3:?worker id}"
FS="${FIN_FS:-$HOME/amel-filesystem}"
B="$FS/paper2/final/L2"
export FIN_KIT="$B/code/kit" G12_KIT="$B/code/amend_kit" G12_PROJECT="$B/code/paper2_radiogenomics"
export FIN_G0_KIT="$B/code/gate0_kit" FIN_INPUTS="$B/inputs" G12_INPUTS="$FS/paper2/amend/inputs"
export FIN_SHARED="$B/shared_$RUN_ID" FIN_LOCAL="${FIN_LOCAL:-$HOME/fin}" FIN_WORKER="$WID" FIN_FS_ROOT="$FS/paper2"
export FIN_DATA="$FS/paper2/gate0/data" FIN_UCSD="${FIN_UCSD:-$FS/paper2/final/ucsd_ptgbm}"
export FIN_STAGE4="$FS/paper2/gate12/runs/gate12_20261130_1451/masks"
export FIN_INDEP="$FS/paper2/amend/nnunet_runs/nnunet_20261204_2303/model"
export G12_NNUNET="$FIN_LOCAL/nnunet" G12_RUN="$FIN_LOCAL" G12_CACHE="$FIN_LOCAL/cache"
export PYTHONPATH="$FIN_KIT:$G12_KIT" FIN_G0_PYTHONPATH="$FIN_KIT:$FIN_G0_KIT:$G12_KIT"
export G0_BASE="$FS/paper2/gate0" G0_PROJECT="$G12_PROJECT" G0_RUN="$FIN_LOCAL/g0run"
export CUBLAS_WORKSPACE_CONFIG=:4096:8 PYTHONUNBUFFERED=1 FIN_BEAT_FILE="$FIN_LOCAL/phase_beat"
P="$B/runs/${RUN_ID}_$WID"; L="$FIN_LOCAL"
mkdir -p "$P" "$L/logs" "$FIN_SHARED/claims"
exec > >(tee -a "$L/logs/run.log") 2>&1
# shellcheck disable=SC1091
source "$FIN_KIT/remote/common_final.sh"
say() { echo "===== $(date '+%F %T') $*"; date '+%F %T' > "$L/phase_beat"; }
say "run $RUN_ID, $ROLE $WID, instance ${INSTANCE_ID:-?} on $(hostname)"
echo "$$" > "$L/run.pid"
rm -f "$L/STOP" "$P/END"

finish() {   # finish <exit code> <reason>
  say "$2"
  echo "$(date '+%F %T') exit_code=$1 $2" > "$P/RUN_DONE"
  final_copy
  touch "$P/END"
  [[ "$ROLE" == main ]] && wait_fetched
  terminate "$2"
  exit "$1"
}
fail_md() {
  { echo "# FAILURE ($(date '+%F %T'), $WID)"; echo; echo "**What failed:** $1"; echo
    echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$L/logs/run.log"; echo '```'; } > "$P/FAILURE.md"
}

# ---------------------------------------------------------------- stuck-run guard (own session)
if [[ -z "${FIN_NO_GUARD:-}" ]]; then
  $(command -v setsid) nohup bash "$FIN_KIT/remote/guard_final.sh" "$P" "$L" "$$" "$ROLE" > "$L/logs/guard.log" 2>&1 < /dev/null &
  say "stuck-run guard started (60 min without progress or STOP: stop, copy, terminate)"
fi

# ---------------------------------------------------------------- 1. environments
if [[ -z "${FIN_SKIP_SETUP:-}" ]]; then
  say "amendment environment (torch 2.7.0, pinned)"
  bash "$G12_KIT/remote/setup_env.sh" "$L/venv" "$L/logs" || { fail_md "amendment environment setup failed"; finish 1 "environment setup failed"; }
  say "Gate 0 environment (PyRadiomics 3.1.0)"
  bash "$FIN_G0_KIT/remote/setup_env.sh" "$HOME/venvs/gate0" "$L/g0env" || { fail_md "Gate 0 environment setup failed"; finish 1 "Gate 0 environment setup failed"; }
  PY="$L/venv/bin/python"; export FIN_G0_PY="$HOME/venvs/gate0/bin/python"
else
  PY="${FIN_PY:?FIN_PY}"; export FIN_G0_PY="${FIN_G0_PY:?FIN_G0_PY}"
fi
date '+%F %T' > "$L/phase_beat"

# ---------------------------------------------------------------- 2. nnU-Net fold checkpoints (Paper 1 V1 models)
mkdir -p "$G12_NNUNET"
cp "$G12_PROJECT/models/nnunet_v1/plans.json" "$G12_PROJECT/models/nnunet_v1/dataset.json" "$G12_NNUNET/"
SRC="${FIN_NNUNET_SRC:-$FS/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres}"
for k in 0 1 2 3 4; do mkdir -p "$G12_NNUNET/fold_$k"; ln -sf "$SRC/fold_$k/checkpoint_final.pth" "$G12_NNUNET/fold_$k/checkpoint_final.pth"; done

# ---------------------------------------------------------------- 3. A0 gate
cd "$FIN_KIT" || finish 1 "kit folder missing"
say "A0 gate"
"$PY" -m fin.a0 "$P/A0" "$RUN_ID" >> "$L/logs/a0.log" 2>&1
rc=$?
tail -12 "$P/A0/A0_REPORT.md" 2>/dev/null
if [[ $rc != 0 ]]; then fail_md "A0 gate FAILED (A0/A0_REPORT.md); no held-out or external file was read"; finish 1 "A0 FAILED"; fi
say "A0 PASSED"

# ---------------------------------------------------------------- 4. claim loop
export FIN_BEAT_FILE="$L/runner_beat"
"$PY" -m fin.runner --role "$ROLE" >> "$L/logs/runner.log" 2>&1 < /dev/null
rc=$?
tail -5 "$L/logs/runner.log"
case $rc in
  0) why="finished ($ROLE)" ;;
  4) why="stopped on request (STOP)" ;;
  5) why="stuck job: stuck-run guard (claims taken over by the other instances after 75 min)"; fail_md "$why" ;;
  70) why="a job failed: every instance stops (FAILURE.md)"; fail_md "$why" ;;
  *) why="runner exited with code $rc"; fail_md "$why" ;;
esac
finish "$rc" "$why"
