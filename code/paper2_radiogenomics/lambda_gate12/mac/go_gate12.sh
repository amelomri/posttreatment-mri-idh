#!/usr/bin/env bash
# LAUNCH (you run this yourself): one A100 with amel-filesystem, the whole Stage 4 + Gate 1 + Gate 2 run started
# detached on it, then this script exits and the Mac can be closed.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/go_gate12.sh
#   RESUME=<run id> bash .../go_gate12.sh      continue an earlier run from amel-filesystem (finished jobs skipped)
# Steps: Mac checks (pre-flight passed, lock matches the code, inputs checksums) -> nothing running on Lambda ->
# A100 availability in us-east-1 (gpu_1x_a100_sxm4, then gpu_1x_a100) -> you type yes (billing starts) -> launch with
# amel-filesystem -> upload code, pre-registration, lock and inputs (checksums verified on the instance) -> API key
# copied (permissions 600; used only for self-termination) -> run started in tmux (nohup if tmux is missing).
# If anything fails after the launch, the instance is terminated at once (it is never left idle).
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
grep -q "ALL 7 ITEMS PASSED" "$KIT_LOCAL/PREFLIGHT_GATE12.md" 2>/dev/null || { echo "PREFLIGHT_GATE12.md does not say ALL 7 ITEMS PASSED: launch refused"; exit 1; }
I="$BUNDLE/inputs"
[[ -f "$I/gate12_lock.json" && -f "$I/PREREGISTRATION_gate12_frozen.md" ]] || { echo "no frozen pre-registration / lock in $I (mac/freeze_gate12.sh)"; exit 1; }
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs checksum differs: launch refused"; exit 1; }
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify || { echo "the code or inputs changed since the freeze: launch refused"; exit 1; }
say "Mac checks passed (pre-flight, lock, inputs)"

# ---------------------------------------------------------------- 2. nothing running, A100 available
running=$(api instances)
[[ -z "$running" ]] || { echo "instances already running on Lambda:"; echo "$running"; echo "nothing launched"; exit 1; }
read -r ITYPE PRICE < <(api available $A100_TYPES)
[[ "$ITYPE" != none ]] || { echo "$A100_TYPES has no capacity in us-east-1 right now: nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
MAXH=$(grep -E '^ *max_hours:' "$KIT_LOCAL/configs/gate12.yaml" | awk '{print $2}')
MAXC=$(grep -E '^ *max_cost_usd:' "$KIT_LOCAL/configs/gate12.yaml" | awk '{print $2}')
LIMH=$(python3 -c "print(round(min($MAXH, $MAXC / $PRICE), 1))")
if [[ -n "${RESUME:-}" ]]; then RUN_ID="$RESUME"; else RUN_ID="gate12_$(date +%Y%m%d_%H%M)"; fi
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: Stage 4 -> Gate 1 -> Gate 2. The instance terminates itself as soon as all jobs are finished and"
echo "the reports written, on a fatal failure, after 60 min without progress, or at the safety limit of $LIMH h"
echo "($MAXH h or \$$MAXC, whichever first). Estimate: about 28-47 h (PREFLIGHT_GATE12.md)."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-gate12")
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
# a freshly booted instance answers SSH slowly at first: wait until it answers 3 times in a row
ok=0
for i in $(seq 1 60); do
  if $SSH true 2>/dev/null; then ok=$((ok + 1)); [[ $ok -ge 3 ]] && break; sleep 5; else ok=0; sleep 10; fi
done
[[ $ok -ge 3 ]] || abort "SSH not stable after about 10 min"
say "SSH ready"
rs() {   # ssh with retries on connection failures only (exit 255); any other exit code is returned at once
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
  for t in 1 2 3 4; do eval "$@" && return 0; say "  copy failed (attempt $t of 4); retrying in 20 s"; sleep 20; done
  return 1
}

# ---------------------------------------------------------------- 4. upload and verify
rs "test -f ~/$REMOTE_DATA/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz" || abort "ALPTDG images not found on amel-filesystem ($REMOTE_DATA)"
rs "ls ~/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth >/dev/null 2>&1 || find ~/amel-filesystem -path '*BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth' | grep -q ." \
  || abort "nnU-Net checkpoints not found on amel-filesystem"
RS="rsync -a --delete --exclude __pycache__ -e \"ssh $SSH_OPTS\""
rs "mkdir -p ~/$REMOTE_BASE/code/kit ~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1 ~/$REMOTE_BASE/inputs ~/$REMOTE_BASE/runs" || abort "mkdir"
rr $RS --exclude PREFLIGHT_rehearsal "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_BASE/code/kit/" || abort "upload kit"
rr $RS "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/" || abort "upload project"
rr rsync -a -e \"ssh $SSH_OPTS\" "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" \
  "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1/" || abort "upload plans"
rr $RS "$I/" "ubuntu@$IP:~/$REMOTE_BASE/inputs/" || abort "upload inputs"
out=$(rs "cd ~/$REMOTE_BASE/inputs && sha256sum -c --quiet SHA256SUMS_inputs" 2>&1); rc=$?
if [[ $rc == 255 ]]; then abort "SSH connection lost during the checksum check (6 attempts)"; fi
if [[ $rc != 0 ]]; then echo "$out" | head -20; abort "inputs checksum differs on the instance (files listed above)"; fi
rr scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" ">/dev/null" && rs "chmod 600 ~/.lambda_env" || abort "API key copy"
say "code, pre-registration, lock and inputs uploaded and verified"

# ---------------------------------------------------------------- 5. start the detached run
ENVS="INSTANCE_ID=$IID G12_LAUNCH_EPOCH=$LAUNCH_EPOCH G12_PRICE=$PRICE G12_INSTANCE_TYPE=$ITYPE"
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s g12 \"env $ENVS bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID > ~/g12_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the run"
sleep 30
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" || abort "the run did not start (see ~/g12/runs/$RUN_ID/logs/run.log on the instance)"
rs "tail -4 ~/g12/runs/$RUN_ID/logs/run.log" 2>/dev/null
trap - INT TERM
# ---------------------------------------------------------------- 6. copy to the Mac every 30 min while it is awake
bash "$KIT_LOCAL/mac/mac_agent_gate12.sh" install "$RUN_ID" \
  && say "Mac copy job installed (every 30 min while the Mac is awake; removes itself at the end)" \
  || say "Mac copy job not installed (the run is not affected; use fetch_gate12.sh)"
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID. You can close the Mac now."
echo "  parallel jobs and estimated end time: shown by status_gate12.sh about 30-60 min after the start"
echo "  status:          bash $KIT_LOCAL/mac/status_gate12.sh"
echo "  fetch results:   bash $KIT_LOCAL/mac/fetch_gate12.sh"
echo "  emergency stop:  bash $KIT_LOCAL/mac/stop_gate12.sh"
