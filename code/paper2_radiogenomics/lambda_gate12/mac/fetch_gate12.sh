#!/usr/bin/env bash
# FETCH: copy all results of the run from amel-filesystem to the Mac and verify the checksums.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/fetch_gate12.sh            (FETCH_NO_CKPT=1: without *.pt checkpoints)
# Instance running: copied through it (results so far). Instance terminated: a small cheap instance is started ONLY
# to read the filesystem, AFTER you type yes; it is terminated right after the copy (also on any failure).
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f "$SESSION_FILE" ]] || { echo "no session ($SESSION_FILE)"; exit 1; }
source "$SESSION_FILE"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
D="$MAC_RESULTS/$RUN_ID"; mkdir -p "$D/run"
EXC=""; [[ -n "${FETCH_NO_CKPT:-}" ]] && EXC="--exclude *.pt"
copy() {   # copy <ip>
  local SSHO="ssh $SSH_OPTS"
  for i in 1 2 3; do
    eval rsync -a --partial $EXC -e \"$SSHO\" "ubuntu@$1:~/$REMOTE_BASE/runs/$RUN_ID/" "$D/run/" && break; sleep 20
  done
  if [[ -f "$D/run/SHA256SUMS" ]]; then
    if [[ -n "$EXC" ]]; then grep -v '\.pt$' "$D/run/SHA256SUMS" > "$D/run/.sums_nockpt"; L=.sums_nockpt; else L=SHA256SUMS; fi
    if ( cd "$D/run" && shasum -a 256 -c --quiet "$L" ); then say "checksums verified: $(wc -l < "$D/run/$L" | tr -d ' ') files in $D/run"
    else say "CHECKSUM DIFFERENCES (files still being written if the run is active; re-run fetch later)"; fi
  else say "no SHA256SUMS yet (the first sync happens 15 min after the start)"; fi
  ls "$D/run" | grep -E "REPORT|STATUS|FAILURE|LIMIT|RUN_DONE" | sed 's/^/   /'
}
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
if [[ "$st" == active ]]; then
  say "instance $INSTANCE_ID active: copying the results saved so far"
  copy "$ip"; exit 0
fi
echo "The run's instance is $st. To read amel-filesystem a small instance must be started (billing starts), used only"
echo "for the copy, and terminated right after."
running=$(api instances); [[ -z "$running" ]] || { echo "instances already running:"; echo "$running"; echo "nothing launched"; exit 1; }
read -r T P < <(api cheapest)
[[ "$T" != none ]] || { echo "no instance type with capacity in us-east-1 right now; try later"; exit 1; }
read -r -p "Launch $T (\$$P/h) to copy the results? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
T0=$(date +%s)
IID=$(api launch "$T" "paper2-gate12-fetch"); [[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
fin() { say "terminating the fetch instance $IID"; api terminate "$IID"
        say "fetch instance time $(( ($(date +%s) - T0) / 60 )) min, about \$$(python3 -c "print(round(($(date +%s) - $T0) / 3600 * $P, 2))")"; }
trap fin EXIT
IP=""
for i in $(seq 1 60); do read -r s ip _ _ < <(api instance "$IID"); [[ "$s" == active && "$ip" != - ]] && { IP=$ip; break; }; sleep 15; done
[[ -n "$IP" ]] || { say "fetch instance not active after 15 min"; exit 1; }
for i in $(seq 1 30); do ssh $SSH_OPTS "ubuntu@$IP" true 2>/dev/null && break; sleep 10; done
copy "$IP"
