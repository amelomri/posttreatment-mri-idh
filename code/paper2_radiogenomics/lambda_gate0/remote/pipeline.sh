#!/usr/bin/env bash
# Gate 0 preparation (protocol v6, Part A steps 3 and 6), fully automatic, ON THE LAMBDA INSTANCE. Started by mac/2_run_on_lambda.sh (nohup): it keeps
# running if the Mac disconnects. Never fits a model on the true IDH labels; never reads the held-out tables.
#   bash pipeline.sh <RUN_ID>
# Layout (amel-filesystem): $BASE/data (ALPTDG uploaded from the Mac, PDGM downloaded here), $BASE/inputs (frozen
# split, tables, PREREGISTRATION, protocol), $BASE/code (this kit + the project), $BASE/runs/<RUN_ID>/{outputs,state}.
# Stages are resumable (state/<stage>.done); a re-run skips what is done. At the end: outputs/RUN_DONE, then (safety
# net) the instance terminates itself GRACE_MIN minutes later if the Mac watcher has not done it; a dead-man timer
# terminates it after MAX_HOURS in any case. Both need ~/.lambda_env (copied by the Mac script) and INSTANCE_ID.
set -uo pipefail
RUN_ID="${1:?run id}"
BASE="$HOME/amel-filesystem/paper2/gate0"
KIT="$BASE/code/kit"
RUN="$BASE/runs/$RUN_ID"; OUT="$RUN/outputs"; ST="$RUN/state"
mkdir -p "$OUT/logs" "$ST"
NCORES=$(nproc --all)          # --all: not limited by OMP_NUM_THREADS (set to 1 below for the worker processes)
export G0_BASE="$BASE" G0_RUN="$RUN" G0_KIT="$KIT" G0_PROJECT="$BASE/code/paper2_radiogenomics"
export G0_JOBS="${G0_JOBS:-$NCORES}" OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONUNBUFFERED=1
# every session starts on a fresh instance: the Python env (local disk) is rebuilt, a failed PDGM download retried
rm -f "$ST/setup_env.done" "$ST/PDGM_FAILED"
export G0_PREREG="$BASE/inputs/PREREGISTRATION.md"
VENV="$HOME/venvs/gate0"
PY="$VENV/bin/python"
GRACE_MIN="${GRACE_MIN:-120}"; MAX_HOURS="${MAX_HOURS:-16}"; ALPTDG_WAIT_H="${ALPTDG_WAIT_H:-12}"
T_START=$(date +%s)
cd "$KIT"

terminate_self() {
  [[ -f "$HOME/.lambda_env" && -n "${INSTANCE_ID:-}" ]] || { echo "(no API key / INSTANCE_ID: instance left running)"; return; }
  source "$HOME/.lambda_env"
  echo "===== $(date '+%F %T') self-terminate $INSTANCE_ID ($1) ====="
  curl -s -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
       -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}"
}
( sleep $((MAX_HOURS * 3600)); echo "dead-man timer: ${MAX_HOURS} h reached" >> "$OUT/logs/pipeline.log"; terminate_self "dead-man ${MAX_HOURS} h" ) &
DEADMAN=$!

finish() {
  rc=$?
  kill "$DEADMAN" 2>/dev/null
  failed=$(ls "$ST"/*.failed 2>/dev/null | xargs -n1 basename 2>/dev/null | sed 's/.failed//' | tr '\n' ' ')
  echo "exit_code=$rc finished=$(date '+%F %T') minutes=$(( ($(date +%s) - T_START) / 60 )) failed_stages=[${failed}]" > "$OUT/RUN_DONE"
  echo "===== $(date '+%F %T') pipeline finished (exit $rc) — RUN_DONE written; failed stages: ${failed:-none} ====="
  echo "waiting ${GRACE_MIN} min for the Mac watcher to copy and terminate; then the safety net terminates"
  sleep $((GRACE_MIN * 60))
  terminate_self "safety net ${GRACE_MIN} min after RUN_DONE"
}
trap finish EXIT
rm -f "$OUT/RUN_DONE"

stage() {   # stage <name> <critical|optional> <command...>
  local name=$1 kind=$2; shift 2
  if [[ -f "$ST/$name.done" ]]; then echo "----- $name: done in an earlier run, skipped"; return 0; fi
  echo; echo "===== $(date '+%F %T') STAGE $name ====="
  local t0=$(date +%s)
  "$@" > >(tee "$OUT/logs/$name.log") 2>&1
  local rc=$?
  local min=$(( ($(date +%s) - t0) / 60 ))
  if [[ $rc == 0 ]]; then
    touch "$ST/$name.done"; rm -f "$ST/$name.failed"; printf "%s\tdone\t%s\n" "$name" "$min" >> "$OUT/timings.tsv"
    echo "----- $name done ($min min)"
  else
    touch "$ST/$name.failed"; printf "%s\tFAILED\t%s\n" "$name" "$min" >> "$OUT/timings.tsv"
    echo "----- $name FAILED (exit $rc, $min min; log outputs/logs/$name.log)"
    if [[ $kind == critical ]]; then echo "critical stage failed: stopping"; package; exit 1; fi
  fi
  return $rc
}
g0() { "$PY" -m "g0.$@"; }
package() {
  echo "===== $(date '+%F %T') packaging outputs"
  mkdir -p "$OUT/code" "$OUT/env"
  tar -czf "$OUT/code/gate0_kit_and_project_src.tar.gz" -C "$BASE/code" kit paper2_radiogenomics/src \
      paper2_radiogenomics/configs 2>/dev/null
  cp "$KIT"/configs/*.yaml "$OUT/configs/" 2>/dev/null || { mkdir -p "$OUT/configs"; cp "$KIT"/configs/*.yaml "$OUT/configs/"; }
  [[ -x "$PY" ]] && "$PY" -m pip freeze > "$OUT/env/pip_freeze_lambda.txt" 2>/dev/null
  cp "$KIT/remote/requirements_gate0.txt" "$OUT/env/"
  [[ -x "$PY" ]] && "$PY" -m g0.parta_checks > /dev/null 2>&1
  [[ -x "$PY" ]] && "$PY" -m g0.report > /dev/null 2>&1
  # all feature parts in one archive (the Mac copies it; the parts folder itself is not copied file by file)
  for c in ALPTDG PDGM; do
    [[ -d "$OUT/features/parts/$c" ]] && tar -czf "$OUT/features/parts_$c.tar.gz" -C "$OUT/features/parts" "$c"
  done
  # (logs/pipeline.log keeps growing until the end and is not in the list)
  ( cd "$OUT" && find . -type f ! -path './features/parts/*' ! -path './logs/pipeline.log' ! -name SHA256SUMS \
      ! -name RUN_DONE -print0 | sort -z \
      | xargs -0 sha256sum > SHA256SUMS )
  # checksums of the data on the filesystem (kept with the run)
  ( cd "$BASE" && [[ -f SHA256SUMS_data ]] && cp SHA256SUMS_data SHA256SUMS_inputs "$OUT/checksums/" 2>/dev/null ) || true
  echo "outputs: $(du -sh "$OUT" | cut -f1)"
}

echo "===== $(date '+%F %T') Gate 0 preparation $RUN_ID on $(hostname) ($NCORES cores, $G0_JOBS workers) ====="
stage setup_env critical  bash "$KIT/remote/setup_env.sh" "$VENV" "$OUT"
rm -f "$ST/sysreport.done"     # instance facts are reported again in every session
stage sysreport optional  g0 sysreport
stage split_v1 critical   g0 verify_data split

# PDGM: already on amel-filesystem since session 2 (get_pdgm.sh skips the download when >= 3000 files are there);
# ALPTDG: on the filesystem too (the Mac's rsync sends nothing new, then the SHA-256 of every file is checked)
if [[ ! -f "$ST/PDGM_READY" ]]; then
  bash "$KIT/remote/get_pdgm.sh" "$BASE/data" "$ST" > "$OUT/logs/pdgm_download.log" 2>&1 &
  PDGM_PID=$!
  echo "PDGM download started in the background (log outputs/logs/pdgm_download.log)"
fi

# process each cohort as soon as its data are there
t_wait=$(date +%s)
while true; do
  a_done=0; p_done=0
  [[ -f "$ST/extract_alptdg.done" || -f "$ST/extract_alptdg.failed" || -f "$ST/verify_alptdg.failed" || -f "$ST/ALPTDG_FAILED" ]] && a_done=1
  [[ -f "$ST/extract_pdgm.done" || -f "$ST/extract_pdgm.failed" || -f "$ST/verify_pdgm.failed" ||
     -f "$ST/imgcheck_pdgm.failed" || -f "$ST/PDGM_FAILED" ]] && p_done=1
  if [[ $a_done == 1 && $p_done == 1 ]]; then break; fi
  if [[ $p_done == 0 && -f "$ST/PDGM_READY" ]]; then
    # protocol v6: PDGM is needed (RQ1, duplicate groups): every PDGM stage is critical
    stage verify_pdgm critical g0 verify_data pdgm
    stage imgcheck_pdgm critical g0 image_checks PDGM
    stage extract_pdgm critical g0 extract PDGM
    continue
  fi
  if [[ $a_done == 0 && -f "$ST/ALPTDG_READY" ]]; then
    stage verify_alptdg critical g0 verify_data alptdg
    stage imgcheck_alptdg critical g0 image_checks ALPTDG
    stage extract_alptdg critical g0 extract ALPTDG
    continue
  fi
  if [[ $a_done == 0 && $(( $(date +%s) - t_wait )) -gt $(( ALPTDG_WAIT_H * 3600 )) ]]; then
    echo "ALPTDG not uploaded after ${ALPTDG_WAIT_H} h: stopping"; touch "$ST/ALPTDG_FAILED"; package; exit 1
  fi
  if [[ $p_done == 0 && -n "${PDGM_PID:-}" ]] && ! kill -0 "$PDGM_PID" 2>/dev/null && [[ ! -f "$ST/PDGM_READY" ]]; then
    [[ -f "$ST/PDGM_FAILED" ]] || echo "download process ended without PDGM_READY" > "$ST/PDGM_FAILED"
    echo "PDGM FAILED: $(cat "$ST/PDGM_FAILED") — protocol v6 needs PDGM: stopping"; package; exit 1
  fi
  sleep 60
done

stage dupcheck critical          g0 dup_check
stage resplit critical           g0 resplit
stage leakcheck_split critical   g0 leakcheck split
stage tables critical            g0 tables
stage leakcheck_tables critical  g0 leakcheck tables
stage gate0_selftest critical    g0 gate0 --selftest
stage gate0_shuffled critical    g0 gate0 --mode shuffled
stage parta_checks optional      g0 parta_checks
package
echo "===== $(date '+%F %T') ALL STAGES FINISHED ====="
