#!/usr/bin/env bash
# The detached run ON THE INSTANCE (started by mac/go_ablation.sh inside tmux, or nohup if tmux is missing). It does
# not depend on the Mac or on SSH. Order:
#   1. environment (clean pinned venv on the instance disk);
#   2. REHEARSAL (unless G12_SKIP_REHEARSAL=1): one fit of the first ablation of G12_ABL_VARIANTS (fold 0, seed 0,
#      2 epochs) on the real development data, then both deterministic passes on 3 patients, in its own run folder
#      <RUN_ID>__rehearsal_<HHMM> with its own claims folder; g12.rehearsal_check writes REHEARSAL_REPORT.md
#      (speed, GPU memory, outputs written). The full queue starts ONLY if it says PASSED;
#   3. the full run (g12.scheduler -> g12.ablation): the fits and passes of G12_ABL_VARIANTS, claimed in the campaign;
#   4. final copy to amel-filesystem with SHA-256 verified, READY_FOR_COPY.txt.
# The instance is NEVER terminated here (AMENDMENT_ablation_20261228.md): Amel copies the results to the Mac
# (mac/copyback_ablation.sh, SHA-256 verified there) and then terminates it herself. No API key is on the instance.
#   bash run.sh <RUN_ID>
# Environment (from go_ablation.sh): G12_BASE, INSTANCE_ID, G12_LAUNCH_EPOCH, G12_PRICE, G12_INSTANCE_TYPE,
# G12_ABL_VARIANTS, G12_CLAIMS, G12_WORKER_ID, G12_STAGE4_MASKS, G12_INDEP_MASKS.
set -uo pipefail
RUN_ID="${1:?run id}"
BASE="${G12_BASE:?G12_BASE (amel-filesystem folder of this instance)}"   # persistent (amel-filesystem)
LOCAL="${G12_LOCAL:-$HOME/g12}"                                 # instance disk
export G12_KIT="$BASE/code/kit" G12_PROJECT="$BASE/code/paper2_radiogenomics" G12_INPUTS="$BASE/inputs"
export G12_DATA="${G12_DATA:-$HOME/amel-filesystem/paper2/gate0/data}"
export G12_RUN="$LOCAL/runs/$RUN_ID" G12_CACHE="$LOCAL/cache" G12_PERSIST="$BASE/runs/$RUN_ID"
export G12_NNUNET="$LOCAL/nnunet" PYTHONPATH="$BASE/code/kit" PYTHONUNBUFFERED=1 CUBLAS_WORKSPACE_CONFIG=:4096:8
export G12_LAUNCH_EPOCH="${G12_LAUNCH_EPOCH:-$(date +%s)}" G12_PRICE="${G12_PRICE:-0}" G12_INSTANCE_TYPE="${G12_INSTANCE_TYPE:-?}"
mkdir -p "$G12_RUN/logs" "$G12_PERSIST" "$G12_CACHE"
LOG="$G12_RUN/logs/run.log"
exec > >(tee -a "$LOG") 2>&1
say() { echo "===== $(date '+%F %T') $*"; }
say "run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?} ${G12_INSTANCE_TYPE}; ablations ${G12_ABL_VARIANTS:-?}; launched $(date -d "@$G12_LAUNCH_EPOCH" '+%F %T' 2>/dev/null || date -r "$G12_LAUNCH_EPOCH" '+%F %T')"
echo "$$" > "$G12_RUN/run.pid"

hold() {   # hold <reason>: the instance stays up for the copy-back; never terminated here
  local msg="$(date '+%F %T') run $RUN_ID ended: $1. NOT terminated: copy the results to the Mac (mac/copyback_ablation.sh), then terminate it yourself (mac/terminate_ablation.sh)."
  echo "$msg" | tee "$G12_PERSIST/READY_FOR_COPY.txt" > "$G12_RUN/READY_FOR_COPY.txt"
}

final_copy() {   # final_copy [<run folder> <persist folder>]
  local src="${1:-$G12_RUN}" dst="${2:-$G12_PERSIST}" ok=1
  say "final copy to amel-filesystem ($dst)"
  if [[ -x "${PY:-}" ]]; then
    for i in 1 2 3; do G12_RUN="$src" G12_PERSIST="$dst" "$PY" -m g12.sync --final && { ok=0; break; }; sleep 20; done
  fi
  if [[ $ok != 0 ]]; then        # the venv may be broken (environment failure): plain copy + checksums
    rsync -a "$src/" "$dst/" && \
      ( cd "$dst" && find . -type f ! -name SHA256SUMS -print0 | sort -z | \
        xargs -0 sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS ) && ok=0
  fi
  [[ $ok == 0 ]] && say "final copy verified" || say "FINAL COPY NOT VERIFIED (see logs)"
}

fail_md() {     # bash fallback when the Python failure report could not be written
  [[ -f "$G12_RUN/FAILURE.md" ]] && return
  { echo "# FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo
    echo "**How to resume:** fix the cause, then RESUME=$RUN_ID bash mac/go_ablation.sh <ablations>"; echo
    echo '## Last 200 lines of the run log'; echo '```'; tail -200 "$LOG"; echo '```'; } > "$G12_RUN/FAILURE.md"
}

# ---------------------------------------------------------------- environment
if [[ -z "${G12_SKIP_SETUP:-}" ]]; then
  say "environment (clean pinned venv on the instance disk)"
  if ! bash "$G12_KIT/remote/setup_env.sh" "$LOCAL/venv" "$G12_RUN/logs"; then
    fail_md "environment setup failed (see logs/run.log)"; final_copy; hold "environment setup failed"; exit 1
  fi
  PY="$LOCAL/venv/bin/python"
else
  PY="${G12_PY:?G12_PY}"
fi
export PY

# ---------------------------------------------------------------- nnU-Net model folder (plans + the five checkpoints)
# (phase 0 verifies them by SHA-256, as every earlier run; the ablations use a random encoder, the plans give its shape)
mkdir -p "$G12_NNUNET"
cp "$G12_PROJECT/models/nnunet_v1/plans.json" "$G12_PROJECT/models/nnunet_v1/dataset.json" "$G12_NNUNET/"
SRC="${G12_NNUNET_SRC:-$HOME/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres}"
if [[ ! -f "$SRC/fold_0/checkpoint_final.pth" ]]; then
  SRC=$(dirname "$(dirname "$(find "$HOME/amel-filesystem" -path '*BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth' 2>/dev/null | head -1)")" 2>/dev/null)
fi
for k in 0 1 2 3 4; do mkdir -p "$G12_NNUNET/fold_$k"; ln -sf "$SRC/fold_$k/checkpoint_final.pth" "$G12_NNUNET/fold_$k/checkpoint_final.pth"; done
say "nnU-Net checkpoints from $SRC (SHA-256 checked in phase 0)"
cd "$G12_KIT"

# ---------------------------------------------------------------- rehearsal (first, on every instance)
if [[ -z "${G12_SKIP_REHEARSAL:-}" ]]; then
  REH_ID="${RUN_ID}__rehearsal_$(date +%H%M)"
  say "REHEARSAL $REH_ID: 1 fit (fold 0, seed 0, 2 epochs) + both deterministic passes on 3 patients"
  (
    export G12_REHEARSAL=1 G12_EPOCHS=2 G12_FOLDS=0 G12_SEEDS=0 G12_DETINF_PATIENTS=3 \
           G12_RUN="$LOCAL/runs/$REH_ID" G12_PERSIST="$BASE/runs/$REH_ID" G12_CLAIMS="$BASE/claims_$REH_ID" \
           G12_WORKER_ID="${G12_WORKER_ID:-instance}_rehearsal"
    mkdir -p "$G12_RUN/logs" "$G12_PERSIST"
    T0=$(date +%s)
    "$PY" -m g12.scheduler >> "$G12_RUN/logs/scheduler.log" 2>&1 < /dev/null
    src=$?
    "$PY" -m g12.rehearsal_check --run "$G12_RUN" --scheduler-exit "$src" --seconds $(( $(date +%s) - T0 ))
    rc=$?
    "$PY" -m g12.sync --final
    exit $rc
  )
  rrc=$?
  cp "$LOCAL/runs/$REH_ID/REHEARSAL_REPORT.md" "$G12_RUN/REHEARSAL_REPORT.md" 2>/dev/null
  if [[ $rrc != 0 ]]; then
    say "REHEARSAL FAILED (REHEARSAL_REPORT.md): the full queue is NOT started"
    fail_md "rehearsal failed: see REHEARSAL_REPORT.md and runs/$REH_ID"
    echo "$(date '+%F %T') exit_code=1 rehearsal failed" > "$G12_RUN/RUN_DONE"
    final_copy; hold "rehearsal failed"; exit 1
  fi
  say "REHEARSAL PASSED: the full queue starts"
fi

# ---------------------------------------------------------------- restore an earlier run of the same id (resume)
if [[ -f "$G12_PERSIST/queue.json" ]]; then say "restoring the run from amel-filesystem"; "$PY" -m g12.sync --restore; fi
rm -f "$G12_RUN/STOP" "$G12_PERSIST/STOP" "$G12_RUN/RUN_DONE" "$G12_PERSIST/READY_FOR_COPY.txt"
for f in FAILURE.md LIMIT_REACHED.md; do [[ -f "$G12_RUN/$f" ]] && mv "$G12_RUN/$f" "$G12_RUN/${f%.md}_before_$(date +%Y%m%d_%H%M).md"; done

# ---------------------------------------------------------------- the scheduler (full run)
say "scheduler (full run)"
# output straight to the log file (no pipe: a left-over child process could otherwise keep a pipe open and block run.sh)
"$PY" -m g12.scheduler ${G12_POLL:+--poll $G12_POLL} >> "$G12_RUN/logs/scheduler.log" 2>&1 < /dev/null
rc=$?
tail -3 "$G12_RUN/logs/scheduler.log"
case $rc in
  0) why="run finished" ;;
  3) why="limit reached (time or cost)" ;;
  4) why="stopped on request (STOP)" ;;
  70) why="FATAL failure (FAILURE.md)" ;;
  *) why="scheduler exited with code $rc (FAILURE.md)"; fail_md "scheduler exit code $rc" ;;
esac
say "$why"
echo "$(date '+%F %T') exit_code=$rc $why" > "$G12_RUN/RUN_DONE"
final_copy
hold "$why"
exit $rc
