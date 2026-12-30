#!/usr/bin/env bash
# STEP 2 (Mac). Run it ONLY AFTER YOU have launched the instance yourself
# (bash ~/paper_cmig/run_kit/lambda_session/step2_launch.sh). This script never launches an instance.
#   ALPTDG_DUA_CONFIRMED=yes bash ~/paper2_radiogenomics/lambda_gate0/mac/2_run_on_lambda.sh
# Fully automatic, keeps the Mac awake (caffeinate):
#   1. checks with the Lambda API that the instance of the session file is active (IP, type, filesystem)
#   2. uploads the code and the inputs, starts remote/pipeline.sh on the instance (nohup: survives a disconnect);
#      the instance starts the PDGM download from TCIA at once
#   3. ALPTDG is already on amel-filesystem: rsync sends only missing or changed files (none expected), then every
#      SHA-256 is verified on the instance and the pipeline is told that ALPTDG is ready (PDGM: reused as well)
#   4. watches every 5 min and copies new results to ~/paper2_gate0_lambda/<run>/
#   5. at RUN_DONE: final copy, SHA-256 check of every copied file, then TERMINATES the instance and reports the
#      instance time and cost. Also terminates if MAX_HOURS is reached or the instance is unreachable for 30 min.
# Re-attach after a Mac crash:  WATCH_ONLY=1 bash .../2_run_on_lambda.sh   (same run, no new upload)
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ "${ALPTDG_DUA_CONFIRMED:-}" == yes ]] || {
  echo "Refused: confirm first that the UCSF-ALPTDG data use agreement allows storage on Lambda (cloud), then run"
  echo "  ALPTDG_DUA_CONFIRMED=yes bash $0"; exit 1; }
[[ -n "${CAFFEINATED:-}" ]] || exec env CAFFEINATED=1 caffeinate -i bash "$0" "$@"
[[ -f "$BUNDLE/SHA256SUMS_data" ]] || { echo "run mac/1_prepare_bundle.sh first"; exit 1; }
[[ -f "$SESSION_FILE" ]] || { echo "no $SESSION_FILE: launch the instance with your kit first"; exit 1; }
source ~/.lambda_env; : "${K:?~/.lambda_env must define K}"
source "$SESSION_FILE"; : "${IP:?}" "${INSTANCE_ID:?}"
SSH="ssh $SSH_OPTS ubuntu@$IP"
RS="rsync -a --partial -e \"ssh $SSH_OPTS\""
log() { echo "$(date '+%F %T') $*"; }

# ---------------------------------------------------------------- 1. the instance (read-only API call)
info=$(curl -s -u "$K:" "$API/instances/$INSTANCE_ID")
read -r st ip itype fs < <(echo "$info" | python3 -c "
import sys, json
d = json.load(sys.stdin).get('data') or {}
print(d.get('status', 'unknown'), d.get('ip') or '-', (d.get('instance_type') or {}).get('name', '-'),
      ','.join(d.get('file_system_names') or []) or '-')")
log "instance $INSTANCE_ID: status=$st ip=$ip type=$itype filesystems=$fs"
[[ "$st" == active ]] || { echo "instance is not active: nothing done (this script never launches one)"; exit 1; }
[[ "$ip" == "$IP" ]] || { echo "IP of the session file ($IP) differs from the API ($ip): stop"; exit 1; }
[[ "$fs" == *amel-filesystem* ]] || { echo "amel-filesystem is not attached: stop"; exit 1; }
PRICE=$(curl -s -u "$K:" "$API/instance-types" | python3 -c "
import sys, json; d = json.load(sys.stdin)['data']; print(d.get('$itype', {}).get('instance_type', {}).get('price_cents_per_hour', 0) / 100)")
LAUNCH_EPOCH=$(stat -f %m "$SESSION_FILE")      # written by step2_launch.sh when the instance became active

mkdir -p "$MAC_RESULTS"
if [[ -n "${WATCH_ONLY:-}" || -n "${RESUME:-}" ]]; then   # RESUME=1: same run, upload again, restart if not running
  RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN")
else
  RUN_ID="gate0v6_$(date +%Y%m%d_%H%M)"
  echo "$RUN_ID" > "$MAC_RESULTS/CURRENT_RUN"
fi
DEST="$MAC_RESULTS/$RUN_ID"; mkdir -p "$DEST/outputs"
R="$REMOTE_BASE/runs/$RUN_ID"
exec > >(tee -a "$DEST/mac_session.log") 2>&1
log "run $RUN_ID; results -> $DEST"

# ---------------------------------------------------------------- 2. code, inputs, start the pipeline
if [[ -z "${WATCH_ONLY:-}" ]]; then
  $SSH "echo connected to \$(hostname); mkdir -p ~/$REMOTE_BASE/code ~/$REMOTE_BASE/data/UCSF-ALPTDG ~/$R/outputs/logs ~/$R/state; \
        rm -f ~/$R/state/ALPTDG_FAILED; ls ~/$R/state" || { echo "ssh failed"; exit 1; }   # a failed upload is retried
  log "uploading code and inputs"
  eval $RS --delete --exclude __pycache__ "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_BASE/code/kit/"
  eval $RS --delete --exclude __pycache__ --exclude work/ --exclude manuscript/ --exclude 'models/nnunet_v1/fold_*' \
       --exclude lambda_gate0/ --exclude tests/ "$PROJECT_LOCAL/" "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/"
  eval $RS --delete "$BUNDLE/inputs/" "ubuntu@$IP:~/$REMOTE_BASE/inputs/"
  eval $RS "$BUNDLE/SHA256SUMS_inputs" "$BUNDLE/SHA256SUMS_data" "ubuntu@$IP:~/$REMOTE_BASE/"
  $SSH "cd ~/$REMOTE_BASE && sha256sum -c --quiet SHA256SUMS_inputs" || { echo "inputs checksum FAILED: stop"; exit 1; }
  log "inputs verified (SHA-256)"
  scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" >/dev/null && $SSH "chmod 600 ~/.lambda_env"   # safety net only
  # [p]: the pattern must not match this check's own command line (bug of the first session)
  if $SSH "pgrep -f '[p]ipeline.sh $RUN_ID' >/dev/null"; then
    log "the pipeline of $RUN_ID is already running on the instance: not started again"
  else
    $SSH "export INSTANCE_ID=$INSTANCE_ID G0_INSTANCE_TYPE=$itype MAX_HOURS=$MAX_HOURS GRACE_MIN=$GRACE_MIN; \
          nohup bash ~/$REMOTE_BASE/code/kit/remote/pipeline.sh $RUN_ID >> ~/$R/outputs/logs/pipeline.log 2>&1 < /dev/null & \
          sleep 5; tail -3 ~/$R/outputs/logs/pipeline.log"
    log "pipeline started on the instance (PDGM download starts there after the environment setup)"
  fi

  # ------------------------------------------------------------ 3. ALPTDG upload + verification
  log "uploading ALPTDG ($(du -sh "$BUNDLE/data" | cut -f1)); resumable (files already on Lambda are skipped)"
  ok=0
  for attempt in $(seq 1 30); do
    if eval $RS --info=progress2 "$BUNDLE/data/UCSF-ALPTDG/" "ubuntu@$IP:~/$REMOTE_BASE/data/UCSF-ALPTDG/"; then ok=1; break; fi
    log "upload interrupted (attempt $attempt of 30); retrying in 60 s"; sleep 60
  done
  if [[ $ok == 1 ]]; then
    log "verifying the SHA-256 of the 2981 ALPTDG files on the instance (a few minutes)"
    if $SSH "cd ~/$REMOTE_BASE && sha256sum -c --quiet SHA256SUMS_data"; then
      $SSH "date '+%F %T' > ~/$R/state/ALPTDG_READY"; log "ALPTDG verified: the pipeline continues with it"
    else
      log "checksum differences: re-sending the differing files (rsync --checksum)"
      eval $RS --checksum "$BUNDLE/data/UCSF-ALPTDG/" "ubuntu@$IP:~/$REMOTE_BASE/data/UCSF-ALPTDG/"
      if $SSH "cd ~/$REMOTE_BASE && sha256sum -c --quiet SHA256SUMS_data"; then
        $SSH "date '+%F %T' > ~/$R/state/ALPTDG_READY"; log "ALPTDG verified after the re-send"
      else
        $SSH "echo checksum > ~/$R/state/ALPTDG_FAILED"; log "ALPTDG checksums still differ: the pipeline stops"
      fi
    fi
  else
    $SSH "echo upload > ~/$R/state/ALPTDG_FAILED"; log "ALPTDG upload failed 30 times: the pipeline stops"
  fi
fi

# ---------------------------------------------------------------- 4. watch + copy
pull() {
  eval $RS --exclude features/parts/ "ubuntu@$IP:~/$R/outputs/" "$DEST/outputs/" 2>/dev/null
}
terminate() {
  log "terminating instance $INSTANCE_ID ($1)"
  curl -s -u "$K:" "$API/instance-operations/terminate" -H "Content-Type: application/json" \
       -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}" >/dev/null
  for i in $(seq 1 20); do
    s=$(curl -s -u "$K:" "$API/instances" | python3 -c "
import sys, json; d = json.load(sys.stdin).get('data', []); print(','.join(x['status'] for x in d if x['id'] == '$INSTANCE_ID') or 'gone')")
    [[ "$s" == gone || "$s" == terminated ]] && break; sleep 15
  done
  end=$(date +%s); h=$(python3 -c "print(round(($end - $LAUNCH_EPOCH) / 3600, 2))")
  cost=$(python3 -c "print(round($h * $PRICE, 2))")
  all=$(curl -s -u "$K:" "$API/instances" | python3 -c "import sys, json; d = json.load(sys.stdin).get('data', []); print('ALL STOPPED' if not d else d)")
  printf "instance %s (%s) terminated %s (%s)\ninstance time about %s h (from the launch to termination)\ncost about \$%s at \$%s/h\nLambda now: %s\n" \
    "$INSTANCE_ID" "$itype" "$(date '+%F %T')" "$1" "$h" "$cost" "$PRICE" "$all" | tee "$DEST/SESSION_COST.txt"
}
unreach=0; t0=$(date +%s)
while true; do
  if $SSH "test -f ~/$R/outputs/RUN_DONE" 2>/dev/null; then
    log "RUN_DONE: $($SSH "cat ~/$R/outputs/RUN_DONE")"
    complete=0
    for attempt in 1 2 3; do
      sleep 20; pull
      if [[ -f "$DEST/outputs/SHA256SUMS" ]] && ( cd "$DEST/outputs" && shasum -a 256 -c --quiet SHA256SUMS ); then complete=1; break; fi
      log "copy not complete yet (attempt $attempt)"; sleep 60
    done
    if [[ $complete == 1 ]]; then
      log "all results copied and verified: $(find "$DEST/outputs" -type f | wc -l | tr -d ' ') files, $(du -sh "$DEST/outputs" | cut -f1)"
      terminate "run finished, results verified on the Mac"
    else
      log "results NOT fully verified on the Mac; everything stays on amel-filesystem ($R)"
      terminate "run finished; copy incomplete (rest on amel-filesystem)"
    fi
    break
  elif $SSH true 2>/dev/null; then
    unreach=0
    pull
    stage=$($SSH "grep -E '^===== .* STAGE|PDGM|identifier folders' ~/$R/outputs/logs/pipeline.log ~/$R/outputs/logs/pdgm_download.log 2>/dev/null | tail -1 | cut -c1-150")
    log "running | $stage"
  else
    unreach=$((unreach + 1)); log "instance not reachable ($unreach/6)"
    if [[ $unreach -ge 6 ]]; then terminate "unreachable for 30 min (results so far on the Mac, the rest on amel-filesystem)"; break; fi
  fi
  if [[ $(( $(date +%s) - t0 )) -gt $(( MAX_HOURS * 3600 )) ]]; then pull; terminate "MAX_HOURS=$MAX_HOURS reached"; break; fi
  sleep 300
done
echo
[[ -f "$DEST/outputs/REPORT.md" ]] && { echo "=== report: $DEST/outputs/REPORT.md"; grep -E "^\*\*|FAILED|PASS|OK" "$DEST/outputs/REPORT.md" | head -30; }
