#!/usr/bin/env bash
# LAUNCH L1 (you run this yourself): UCSD-PTGBM download (images and segmentations only) + format check, on one small
# Lambda instance with amel-filesystem. No model is run; no clinical or molecular file goes to Lambda.
#   bash ~/paper2_radiogenomics/lambda_L1/mac/go_L1.sh
# Options (environment): NO_WATCH=1 (do not keep this terminal watching; run watch_L1.sh later);
#   L1_LABEL_VALUES=0 (skip the distinct label values of the segmentation files); ITYPE_WANT=<type> (instead of the
#   cheapest 1-GPU type with capacity); RESUME=<run id> (relaunch an earlier run: finished downloads are skipped).
# Steps: Mac checks (kit checksums, Aspera package digest) -> NO instance running on your Lambda account -> cheapest
# 1-GPU type with capacity in us-east-1 (at most $MAX_PRICE/h) -> you type yes (billing starts) -> launch with
# amel-filesystem -> upload the kit (checksums verified on the instance) -> API key copied (permissions 600; used only
# for self-termination) -> run started in tmux -> this terminal watches it (watch_L1.sh; Ctrl-C stops only the
# watching). If anything fails after the launch and before the run starts, the instance is terminated at once.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
( cd "$KIT_LOCAL" && shasum -a 256 -c --quiet SHA256SUMS_kit ) || { echo "kit files differ from SHA256SUMS_kit: launch refused"; exit 1; }
echo "$ASCLI_SHA  $KIT_LOCAL/vendor/$ASCLI_TGZ" | shasum -a 256 -c --quiet || { echo "Aspera package digest differs: launch refused"; exit 1; }
[[ -f "$KIT_LOCAL/links.env" ]] || { echo "links.env missing"; exit 1; }
say "Mac checks passed (kit checksums, Aspera package digest)"

# ---------------------------------------------------------------- 2. nothing running; instance type and price
running=$(api instances 2>&1) || { echo "Lambda API not reachable: nothing launched"; exit 1; }
if [[ -n "$running" ]]; then
  echo "instances already on your Lambda account:"; echo "$running"
  echo "nothing launched (L1 starts only when no instance is running)"; exit 1
fi
say "no instance running on your Lambda account"
if [[ -n "${ITYPE_WANT:-}" ]]; then read -r ITYPE PRICE < <(api available "$ITYPE_WANT"); else read -r ITYPE PRICE < <(api cheapest); fi
[[ "$ITYPE" != none ]] || { echo "no capacity in us-east-1 right now (${ITYPE_WANT:-any 1-GPU type}): nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
RUN_ID="${RESUME:-L1_$(date +%Y%m%d_%H%M)}"
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: download of the two UCSD-PTGBM packages (images and segmentations, about 45 GB) to"
echo "~/$REMOTE_DATA, then the format check (headers, SHA-256, IDs$( [[ "${L1_LABEL_VALUES:-1}" == 1 ]] && echo ", distinct label values of the segmentation files")). No model is run."
echo "Each package is listed first: any file that is not an image or segmentation stops L1 before the download."
echo "The instance terminates itself at the end (once this Mac has copied the report, or 30 min later), on a failure,"
echo "or after 60 min without progress. Estimate: 1-2 h, about \$$(python3 -c "print(round(1.5 * $PRICE, 2))")."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-L1")
[[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
printf "INSTANCE_ID=%s\nRUN_ID=%s\nLAUNCH_EPOCH=%s\nPRICE=%s\nITYPE=%s\n" "$IID" "$RUN_ID" "$LAUNCH_EPOCH" "$PRICE" "$ITYPE" > "$SESSION_FILE"
abort() {
  say "FAILED after the launch: $1 -> terminating $IID"
  api terminate "$IID"
  echo "STATE=terminated_by_go_script ($1)" >> "$SESSION_FILE"
  exit 1
}
trap 'abort "interrupted"' INT TERM
say "launched $IID; waiting until it is active (2-10 min)"
IP=""
for i in $(seq 1 60); do
  read -r st ip _ fs < <(api instance "$IID")
  say "  status=$st ip=$ip"
  if [[ "$st" == active && "$ip" != - ]]; then IP=$ip; break; fi
  [[ "$st" == terminated || "$st" == gone ]] && abort "instance $st while booting"
  sleep 15
done
[[ -n "$IP" ]] || abort "not active after 15 min"
[[ "$fs" == *amel-filesystem* ]] || abort "amel-filesystem not attached"
echo "IP=$IP" >> "$SESSION_FILE"
SSH="ssh $SSH_OPTS ubuntu@$IP"
ok=0
for i in $(seq 1 60); do
  if $SSH true 2>/dev/null; then ok=$((ok + 1)); [[ $ok -ge 3 ]] && break; sleep 5; else ok=0; sleep 10; fi
done
[[ $ok -ge 3 ]] || abort "SSH not stable after about 10 min"
say "SSH ready"
rs() {   # ssh with retries on connection failures only (exit 255)
  local rc t
  for t in 1 2 3 4 5 6; do
    $SSH "$@"; rc=$?
    [[ $rc != 255 ]] && return $rc
    say "  SSH connection failed (attempt $t of 6); retrying in 20 s"; sleep 20
  done
  return 255
}
rr() {   # rsync / scp with retries
  local t
  for t in 1 2 3 4; do "$@" && return 0; say "  copy failed (attempt $t of 4); retrying in 20 s"; sleep 20; done
  return 1
}

# ---------------------------------------------------------------- 4. upload and verify
rs "mkdir -p ~/$REMOTE_KIT ~/$REMOTE_RUNS ~/$REMOTE_DATA" || abort "mkdir"
rr rsync -a --delete --exclude __pycache__ --exclude .DS_Store -e "ssh $SSH_OPTS" "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_KIT/" || abort "upload kit"
out=$(rs "cd ~/$REMOTE_KIT && sha256sum -c --quiet SHA256SUMS_kit" 2>&1); rc=$?
[[ $rc == 255 ]] && abort "SSH connection lost during the checksum check"
[[ $rc == 0 ]] || { echo "$out" | head -20; abort "kit checksum differs on the instance"; }
rr scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" >/dev/null && rs "chmod 600 ~/.lambda_env" || abort "API key copy"
say "kit uploaded and verified; API key copied (600)"

# ---------------------------------------------------------------- 5. start the detached run
ENVS="INSTANCE_ID=$IID L1_LABEL_VALUES=${L1_LABEL_VALUES:-1} L1_ALLOW_EXT=${L1_ALLOW_EXT:-} L1_NO_LISTING_OK=${L1_NO_LISTING_OK:-}"
rs "pgrep -f '[r]un_L1.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s l1 \"env $ENVS bash ~/$REMOTE_KIT/remote/run_L1.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_KIT/remote/run_L1.sh $RUN_ID > ~/l1_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the run"
sleep 20
rs "pgrep -f '[r]un_L1.sh $RUN_ID' >/dev/null"; rc=$?
if [[ $rc == 255 ]]; then
  trap - INT TERM
  say "SSH lost after the start; the instance is NOT terminated (the run is detached and terminates itself)."
  say "Watch it later with: bash $KIT_LOCAL/mac/watch_L1.sh"
  exit 2
fi
[[ $rc == 0 ]] || abort "the run did not start (see ~/$REMOTE_RUNS/$RUN_ID/logs/run.log on amel-filesystem)"
rs "tail -4 ~/$REMOTE_RUNS/$RUN_ID/logs/run.log" 2>/dev/null
trap - INT TERM
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID."
echo "  watch (copies the report at the end):  bash $KIT_LOCAL/mac/watch_L1.sh"
echo "  status now:                            bash $KIT_LOCAL/mac/status_L1.sh"
echo "  emergency stop:                        bash $KIT_LOCAL/mac/stop_L1.sh"
[[ "${NO_WATCH:-}" == 1 ]] && exit 0
echo "Watching now (Ctrl-C stops only the watching; the run continues and terminates itself)."
exec caffeinate -i bash "$KIT_LOCAL/mac/watch_L1.sh"
