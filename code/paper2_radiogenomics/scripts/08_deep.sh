#!/usr/bin/env bash
# Step 8: deep models (GPU), resumable.
#   SMOKE=1 bash scripts/08_deep.sh          2 epochs on 16 scans (written to work/runs/smoke/, never resumed by real runs)
#   bash scripts/08_deep.sh                  PHASE 1 (default): scripts/grid_phase1.txt = Gates 1 and 2 (20 runs), then
#                                            the gate reports (work/tables/phase1_report.md) and STOP for the decision
#   PHASE=2 bash scripts/08_deep.sh          only after the decision: the full grid scripts/grid.txt (135 runs; the
#                                            Phase 1 runs are already done and are skipped)
# Options (environment): SETTINGS="E2 E5" / VARIANTS="proposed" (only these lines), PARALLEL=2 (two runs at a time on
# one GPU: use it only if nvidia-smi showed < 12 GB and < 70% GPU use during the timed run), LOCAL_CACHE=1 (copy
# work/cache, about 11 GB, to the instance disk once and read it from there instead of the network filesystem).
# Logs: work/runs/logs/<setting>_<variant>_fold<k>_seed<s>.log; a failed run is reported and the others continue.
source "$(dirname "$0")/common.sh"
if [[ "${SMOKE:-0}" == "1" ]]; then
  $PY -m radiogenomics.train --setting E2 --variant proposed --fold 0 --seed 0 --epochs 2 --limit 16
  exit 0
fi
PHASE="${PHASE:-1}"
if [[ "$PHASE" == "1" ]]; then GRID="${GRID:-$HERE/scripts/grid_phase1.txt}"; else GRID="${GRID:-$HERE/scripts/grid.txt}"; fi
PARALLEL="${PARALLEL:-1}"
N_FOLDS=5
work() { $PY -c "from radiogenomics.io_utils import paths; print(paths()['work']['$1'])"; }   # configs/paths.yaml
CACHE=$(work cache); LOGS="$(work runs)/logs"
if [[ "${LOCAL_CACHE:-0}" == "1" ]]; then
  export PAPER2_CACHE="$HOME/p2_cache"           # instance disk (wiped at termination; copied again next session)
  rsync -a "$CACHE/" "$PAPER2_CACHE/"
  echo "cache copied to $PAPER2_CACHE ($(du -sh "$PAPER2_CACHE" | cut -f1))"
fi
mkdir -p "$LOGS"
JOBS=$(sed 's/#.*//' "$GRID" | awk -v S=" ${SETTINGS:-} " -v V=" ${VARIANTS:-} " -v NF_=$N_FOLDS '
  NF >= 3 && (S == "  " || index(S, " " $1 " ")) && (V == "  " || index(V, " " $2 " ")) {
    for (i = 3; i <= NF; i++) for (f = 0; f < NF_; f++) print $1, $2, $i, f }')
echo "$(echo "$JOBS" | grep -c .) runs, $PARALLEL at a time"
export PY LOGS
echo "$JOBS" | xargs -P "$PARALLEL" -L 1 bash -c '
  S=$0; V=$1; SEED=$2; F=$3; LOG="$LOGS/${S}_${V}_fold${F}_seed${SEED}.log"
  if "$PY" -m radiogenomics.train --setting $S --variant $V --fold $F --seed $SEED --resume > "$LOG" 2>&1; then
    echo "$(date +%H:%M) done   $S $V fold $F seed $SEED"
  else echo "$(date +%H:%M) FAILED $S $V fold $F seed $SEED (log: $LOG)"; fi' || true
grep -l "Traceback" "$LOGS"/*.log 2>/dev/null | sed 's/^/failed run, see /' || true
if [[ "$PHASE" == "1" && -z "${NO_REPORT:-}" ]]; then
  $PY -m radiogenomics.phase1 gate1 || true
  $PY -m radiogenomics.phase1 gate2 || true
  $PY -m radiogenomics.freeze || true
  echo "PHASE 1 DONE: read work/tables/phase1_report.md. STOP here (terminate the instance if no other step runs);"
  echo "the remaining runs only after the decision: PHASE=2 bash scripts/08_deep.sh"
fi
