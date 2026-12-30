#!/usr/bin/env bash
# LAUNCH L2S (you run this yourself): the 3 superseded amendment input files on amel-filesystem (paper2/amend/inputs:
# amend_lock.json, PREREGISTRATION_amend_frozen.md, SHA256SUMS_inputs of 4 December) are replaced by the frozen
# 7 December versions; the old ones are moved to paper2/amend/inputs_superseded_20261207/ (read-only), not deleted.
# Fix approved by the investigator, 11 Dec 2026, after the A0 stop of L2 run final_20261211_1928. One small Lambda
# instance with amel-filesystem; no GPU work; no held-out or external file is read.
#   bash ~/paper2_radiogenomics/lambda_L2S/mac/go_L2S.sh
# Options (environment): NO_WATCH=1 (do not keep this terminal watching; run watch_L2S.sh later);
#   ITYPE_WANT=<type> (instead of the cheapest 1-GPU type with capacity).
# Steps: Mac checks (kit checksums; kit copies = the Mac bundle; g12.lock --verify on the Mac with the kit's code and
# the bundle) -> NO instance running on your Lambda account -> cheapest 1-GPU type with capacity in us-east-1 (at most
# $MAX_PRICE/h) -> you type yes (billing starts) -> launch with amel-filesystem -> upload the kit (checksums verified on
# the instance) -> API key copied (permissions 600; used only for self-termination) -> run started in tmux -> this
# terminal watches it (watch_L2S.sh; Ctrl-C stops only the watching). If anything fails after the launch and before
# the run starts, the instance is terminated at once.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
( cd "$KIT_LOCAL" && shasum -a 256 -c --quiet SHA256SUMS_kit ) || { echo "kit files differ from SHA256SUMS_kit: launch refused"; exit 1; }
"$PY_MAC" -I - "$KIT_LOCAL" "$AMEND_BUNDLE/inputs" "$FINAL_INPUTS" <<'EOF' || { echo "kit copies differ from the Mac bundle: launch refused"; exit 1; }
import hashlib, json, sys
from pathlib import Path
kit, I, F = map(Path, sys.argv[1:4])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
E = json.loads((kit / "expected.json").read_text()); FH = json.loads((F / "frozen_hashes.json").read_text())
names = {p.name for p in I.iterdir() if p.is_file() and p.name != ".DS_Store"}
assert names == set(E["replace"]) | set(E["keep"]), "bundle file set"
assert all(sha(I / n) == h == sha(kit / "frozen" / n) for n, h in E["replace"].items()), "frozen copies"
assert all(sha(I / n) == h for n, h in E["keep"].items()), "unchanged files"
assert E["replace"]["amend_lock.json"] == FH["amend_lock_json"] and E["amend_code"] == FH["amend_code"], "final record"
EOF
( cd "$KIT_LOCAL/amend_kit" && G12_INPUTS="$AMEND_BUNDLE/inputs" G12_KIT="$KIT_LOCAL/amend_kit" G12_PROJECT="$KIT_LOCAL/project" \
    PYTHONPATH="$KIT_LOCAL/amend_kit" "$PY_MAC" -m g12.lock --verify ) || { echo "g12.lock --verify failed on the Mac: launch refused"; exit 1; }
say "Mac checks passed (kit checksums, kit copies = Mac bundle, g12.lock --verify with the kit's code)"

# ---------------------------------------------------------------- 2. nothing running; instance type and price
running=$(api instances 2>&1) || { echo "Lambda API not reachable: nothing launched"; exit 1; }
if [[ -n "$running" ]]; then
  echo "instances already on your Lambda account:"; echo "$running"
  echo "nothing launched (L2S starts only when no instance is running)"; exit 1
fi
say "no instance running on your Lambda account"
if [[ -n "${ITYPE_WANT:-}" ]]; then read -r ITYPE PRICE < <(api available "$ITYPE_WANT"); else read -r ITYPE PRICE < <(api cheapest); fi
[[ "$ITYPE" != none ]] || { echo "no capacity in us-east-1 right now (${ITYPE_WANT:-any 1-GPU type}): nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
RUN_ID="L2S_$(date +%Y%m%d_%H%M)"
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: on amel-filesystem, paper2/amend/inputs: amend_lock.json, PREREGISTRATION_amend_frozen.md and"
echo "SHA256SUMS_inputs (4 December) are moved to paper2/amend/inputs_superseded_20261207/ (read-only, not deleted) and"
echo "replaced by the frozen 7 December versions (lock 507f14b8...). Then: whole folder = the Mac checksums, and"
echo "g12.lock --verify. If the folder is not exactly as expected, it STOPS with nothing changed."
echo "No held-out or external file is read. The instance terminates itself at the end (once this Mac has copied the"
echo "report, or 30 min later), on a failure, or after 60 min without progress. Estimate: 10-15 min, about \$$(python3 -c "print(round(0.25 * $PRICE, 2))")."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-L2S")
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
rs "mkdir -p ~/$REMOTE_KIT ~/$REMOTE_RUNS && test -d ~/$REMOTE_AMEND" || abort "mkdir, or paper2/amend/inputs not on amel-filesystem"
rr rsync -a --delete --exclude __pycache__ --exclude .DS_Store -e "ssh $SSH_OPTS" "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_KIT/" || abort "upload kit"
out=$(rs "cd ~/$REMOTE_KIT && sha256sum -c --quiet SHA256SUMS_kit" 2>&1); rc=$?
[[ $rc == 255 ]] && abort "SSH connection lost during the checksum check"
[[ $rc == 0 ]] || { echo "$out" | head -20; abort "kit checksum differs on the instance"; }
rr scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" >/dev/null && rs "chmod 600 ~/.lambda_env" || abort "API key copy"
say "kit uploaded and verified; API key copied (600)"

# ---------------------------------------------------------------- 5. start the detached run
ENVS="INSTANCE_ID=$IID"
rs "pgrep -f '[r]un_L2S.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s l2s \"env $ENVS bash ~/$REMOTE_KIT/remote/run_L2S.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_KIT/remote/run_L2S.sh $RUN_ID > ~/l2s_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the run"
sleep 20
rs "test -f ~/$REMOTE_RUNS/$RUN_ID/run.pid && { pgrep -f '[r]un_L2S.sh $RUN_ID' >/dev/null || test -f ~/$REMOTE_RUNS/$RUN_ID/END; }"; rc=$?
if [[ $rc == 255 ]]; then
  trap - INT TERM
  say "SSH lost after the start; the instance is NOT terminated (the run is detached and terminates itself)."
  say "Watch it later with: bash $KIT_LOCAL/mac/watch_L2S.sh"
  exit 2
fi
[[ $rc == 0 ]] || abort "the run did not start (see ~/$REMOTE_RUNS/$RUN_ID/logs/run.log on amel-filesystem)"
rs "tail -4 ~/$REMOTE_RUNS/$RUN_ID/logs/run.log" 2>/dev/null
trap - INT TERM
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID."
echo "  watch (copies the report at the end):  bash $KIT_LOCAL/mac/watch_L2S.sh"
echo "  status now:                            bash $KIT_LOCAL/mac/status_L2S.sh"
echo "  emergency stop:                        bash $KIT_LOCAL/mac/stop_L2S.sh"
[[ "${NO_WATCH:-}" == 1 ]] && exit 0
echo "Watching now (Ctrl-C stops only the watching; the run continues and terminates itself)."
exec caffeinate -i bash "$KIT_LOCAL/mac/watch_L2S.sh"
