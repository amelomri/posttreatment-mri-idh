#!/usr/bin/env bash
# The detached run ON THE INSTANCE (started by mac/go_gate12.sh inside tmux, or nohup if tmux is missing). It does not
# depend on the Mac or on SSH. At the end, on a fatal failure, at a limit, or on a STOP request: final copy of
# everything to amel-filesystem with checksums verified, then the instance terminates itself through the Lambda API.
#   bash run.sh <RUN_ID>
# Environment (from go_gate12.sh): INSTANCE_ID, G12_LAUNCH_EPOCH, G12_PRICE, G12_INSTANCE_TYPE.
# Rehearsal on the Mac: G12_DRY_TERMINATE=1 (no API call), G12_SKIP_SETUP=1 + G12_PY, G12_NO_GPU=1, and the folder
# variables below overridden.
set -uo pipefail
RUN_ID="${1:?run id}"
BASE="${G12_BASE:-$HOME/amel-filesystem/paper2/gate12}"        # persistent (amel-filesystem)
LOCAL="${G12_LOCAL:-$HOME/g12}"                                 # instance disk
export G12_KIT="$BASE/code/kit" G12_PROJECT="$BASE/code/paper2_radiogenomics" G12_INPUTS="$BASE/inputs"
export G12_DATA="${G12_DATA:-$HOME/amel-filesystem/paper2/gate0/data}"
export G12_RUN="$LOCAL/runs/$RUN_ID" G12_CACHE="$LOCAL/cache" G12_PERSIST="$BASE/runs/$RUN_ID"
export G12_NNUNET="$LOCAL/nnunet" PYTHONPATH="$BASE/code/kit" PYTHONUNBUFFERED=1
export G12_LAUNCH_EPOCH="${G12_LAUNCH_EPOCH:-$(date +%s)}" G12_PRICE="${G12_PRICE:-0}" G12_INSTANCE_TYPE="${G12_INSTANCE_TYPE:-?}"
mkdir -p "$G12_RUN/logs" "$G12_PERSIST" "$G12_CACHE"
LOG="$G12_RUN/logs/run.log"
exec > >(tee -a "$LOG") 2>&1
say() { echo "===== $(date '+%F %T') $*"; }
say "run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?} ${G12_INSTANCE_TYPE}; launched $(date -r "$G12_LAUNCH_EPOCH" '+%F %T' 2>/dev/null || date -d "@$G12_LAUNCH_EPOCH" '+%F %T')"
echo "$$" > "$G12_RUN/run.pid"

terminate() {   # terminate <reason>
  echo "$(date '+%F %T') terminating: $1" | tee -a "$G12_PERSIST/TERMINATION.txt"
  if [[ "${G12_DRY_TERMINATE:-}" == 1 ]]; then echo "DRY RUN: the Lambda API would now be called to terminate ${INSTANCE_ID:-?}" | tee -a "$G12_PERSIST/TERMINATION.txt"; return; fi
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "no API key or INSTANCE_ID: CANNOT TERMINATE (instance left running)"; return; }
  # shellcheck disable=SC1091
  source "$HOME/.lambda_env"
  for i in 1 2 3 4 5; do
    r=$(curl -s -m 30 -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
         -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
    echo "terminate response: $r"; [[ "$r" == *terminated_instances* ]] && break; sleep 30
  done
}

final_copy() {
  say "final copy to amel-filesystem"
  local ok=1
  if [[ -x "${PY:-}" ]]; then
    for i in 1 2 3; do "$PY" -m g12.sync --final && { ok=0; break; }; sleep 20; done
  fi
  if [[ $ok != 0 ]]; then        # the venv may be broken (environment failure): plain copy + checksums
    rsync -a --exclude nnunet_inputs "$G12_RUN/" "$G12_PERSIST/" && \
      ( cd "$G12_PERSIST" && find . -type f ! -name SHA256SUMS ! -path './nnunet_inputs/*' -print0 | sort -z | \
        xargs -0 sha256sum > SHA256SUMS && sha256sum -c --quiet SHA256SUMS ) && ok=0
  fi
  [[ $ok == 0 ]] && say "final copy verified" || say "FINAL COPY NOT VERIFIED (see logs)"
}

fail_md() {     # bash fallback when the Python failure report could not be written
  [[ -f "$G12_RUN/FAILURE.md" ]] && return
  { echo "# FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo
    echo "**How to resume:** fix the cause, then RESUME=$RUN_ID bash mac/go_gate12.sh"; echo
    echo '## Last 200 lines of the run log'; echo '```'; tail -200 "$LOG"; echo '```'; } > "$G12_RUN/FAILURE.md"
}

# ---------------------------------------------------------------- dead-man timer (independent process)
LIM=$(python3 - "$G12_KIT/configs/gate12.yaml" "$G12_LAUNCH_EPOCH" "$G12_PRICE" <<'PY'
import re, sys
t = open(sys.argv[1]).read()
m = re.search(r"max_hours:\s*([\d.]+)", t); n = re.search(r"max_cost_usd:\s*([\d.]+)", t)
h = float(m.group(1)) if m else float("inf"); c = float(n.group(1)) if n else float("inf")
price = float(sys.argv[3]); lim = min(h, c / price) if price > 0 else h
print("none" if lim == float("inf") else int(float(sys.argv[2]) + lim * 3600 + 15 * 60))
PY
)
if [[ "$LIM" == none ]]; then
  say "dead-man timer: none (no time or cost limit since 2026-12-01; the stuck-run rule and the end of the run terminate)"
elif [[ -z "${G12_NO_DEADMAN:-}" ]]; then
  ( export INSTANCE_ID="${INSTANCE_ID:-}" G12_DRY_TERMINATE="${G12_DRY_TERMINATE:-}"
    $(command -v setsid) nohup bash "$G12_KIT/remote/deadman.sh" "$LIM" "$G12_RUN/run.pid" "$G12_PERSIST/TERMINATION.txt" \
      > "$G12_RUN/logs/deadman.log" 2>&1 < /dev/null & echo $! > "$G12_RUN/deadman.pid" )
  say "dead-man timer: terminates at $(date -r "$LIM" '+%F %T' 2>/dev/null || date -d "@$LIM" '+%F %T') in any case"
fi

# ---------------------------------------------------------------- environment
if [[ -z "${G12_SKIP_SETUP:-}" ]]; then
  say "environment (clean pinned venv on the instance disk)"
  if ! bash "$G12_KIT/remote/setup_env.sh" "$LOCAL/venv" "$G12_RUN/logs"; then
    fail_md "environment setup failed (see logs/run.log)"; final_copy; terminate "environment setup failed"; exit 1
  fi
  PY="$LOCAL/venv/bin/python"
else
  PY="${G12_PY:?G12_PY}"
fi
export PY

# ---------------------------------------------------------------- restore an earlier run of the same id (resume)
if [[ -f "$G12_PERSIST/queue.json" ]]; then say "restoring the run from amel-filesystem"; "$PY" -m g12.sync --restore; fi
rm -f "$G12_RUN/STOP" "$G12_PERSIST/STOP" "$G12_RUN/RUN_DONE"      # a new launch is a deliberate decision to continue
for f in FAILURE.md LIMIT_REACHED.md; do [[ -f "$G12_RUN/$f" ]] && mv "$G12_RUN/$f" "$G12_RUN/${f%.md}_before_$(date +%Y%m%d_%H%M).md"; done

# ---------------------------------------------------------------- nnU-Net model folder (plans + the five checkpoints)
mkdir -p "$G12_NNUNET"
cp "$G12_PROJECT/models/nnunet_v1/plans.json" "$G12_PROJECT/models/nnunet_v1/dataset.json" "$G12_NNUNET/"
SRC="${G12_NNUNET_SRC:-$HOME/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres}"
if [[ ! -f "$SRC/fold_0/checkpoint_final.pth" ]]; then
  SRC=$(dirname "$(dirname "$(find "$HOME/amel-filesystem" -path '*BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth' 2>/dev/null | head -1)")" 2>/dev/null)
fi
for k in 0 1 2 3 4; do mkdir -p "$G12_NNUNET/fold_$k"; ln -sf "$SRC/fold_$k/checkpoint_final.pth" "$G12_NNUNET/fold_$k/checkpoint_final.pth"; done
say "nnU-Net checkpoints from $SRC (SHA-256 checked in phase 0)"

# ---------------------------------------------------------------- the scheduler
cd "$G12_KIT"
say "scheduler"
# output straight to the log file (no pipe: a left-over child process could otherwise keep a pipe open and block run.sh)
"$PY" -m g12.scheduler ${G12_NO_GPU:+--no-gpu} ${G12_POLL:+--poll $G12_POLL} >> "$G12_RUN/logs/scheduler.log" 2>&1 < /dev/null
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
terminate "$why"
[[ "${G12_DRY_TERMINATE:-}" == 1 && -f "$G12_RUN/deadman.pid" ]] && kill "$(cat "$G12_RUN/deadman.pid")" 2>/dev/null
exit $rc
