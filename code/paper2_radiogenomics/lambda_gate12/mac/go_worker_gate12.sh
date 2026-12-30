#!/usr/bin/env bash
# LAUNCH ONE HELPER INSTANCE (you run this yourself; once per helper: N = 1, 2 or 3). The helper works next to the main
# run (instance 1) on the jobs it has not done, claiming each job on amel-filesystem so that no job runs twice
# (g12/worker.py, configs/gate12.yaml "workers"). It terminates itself when no job is left to claim.
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/go_worker_gate12.sh 1
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/go_worker_gate12.sh 2      (a second helper, etc.)
# The same N again later = restart of that helper's run (finished jobs and its claims kept).
# NEVER touches the main run: its code, inputs and lock (amel-filesystem paper2/gate12/code, inputs) are not written;
# the helper has its own copies in paper2/gate12w/. The main run's folder is only read; the helper writes one file
# there, STOP, once every run of arms A and B is finished (allowed by the investigator, 2026-12-01).
# Steps: Mac checks (pre-flight, lock, inputs) -> main run's Stage 4 PASSED on amel-filesystem (read through the main
# instance) -> gpu_1x_a100_sxm4 available at <= $1.99/h -> you type yes (billing starts) -> launch -> upload to
# paper2/gate12w and verify -> helper started in tmux -> Mac copy job for this helper.
set -uo pipefail
N="${1:?usage: go_worker_gate12.sh <helper number 1-3>}"
[[ "$N" =~ ^[1-9]$ ]] || { echo "helper number must be 1-9"; exit 1; }
export SESSION_FILE=~/paper2_gate12_results/.session_w$N AGENT_LABEL=com.paper2.gate12sync.w$N
export REMOTE_BASE=amel-filesystem/paper2/gate12w
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
MAIN_SESSION=$MAC_RESULTS/.session
MAIN_RUN="${MAIN_RUN:-$(grep '^RUN_ID=' "$MAIN_SESSION" 2>/dev/null | cut -d= -f2)}"
MAIN_IID=$(grep '^INSTANCE_ID=' "$MAIN_SESSION" 2>/dev/null | cut -d= -f2)
[[ -n "$MAIN_RUN" ]] || { echo "main run unknown ($MAIN_SESSION)"; exit 1; }
RUN_ID="${MAIN_RUN}_w$N"

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
grep -q "ALL 7 ITEMS PASSED" "$KIT_LOCAL/PREFLIGHT_GATE12.md" 2>/dev/null || { echo "PREFLIGHT_GATE12.md does not say ALL 7 ITEMS PASSED: launch refused"; exit 1; }
grep -q "HELPER REHEARSAL PASSED" "$KIT_LOCAL/PREFLIGHT_GATE12.md" 2>/dev/null || { echo "PREFLIGHT_GATE12.md does not record the helper rehearsal: launch refused"; exit 1; }
I="$BUNDLE/inputs"
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs checksum differs: launch refused"; exit 1; }
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify || { echo "the code or inputs changed since the lock: launch refused"; exit 1; }
say "Mac checks passed (pre-flight, helper rehearsal, lock, inputs); helper w$N, run $RUN_ID, main run $MAIN_RUN"

# ---------------------------------------------------------------- 2. this helper not running yet; main run Stage 4; capacity
if [[ -f "$SESSION_FILE" ]]; then
  OLD=$(grep '^INSTANCE_ID=' "$SESSION_FILE" | cut -d= -f2)
  read -r ost _ _ _ < <(api instance "$OLD")
  [[ "$ost" == active || "$ost" == booting ]] && { echo "helper w$N is already running (instance $OLD, $ost): nothing launched"; exit 1; }
fi
echo "instances running now:"; api instances | sed 's/^/   /'
read -r mst mip _ _ < <(api instance "$MAIN_IID")
if [[ "$mst" == active ]]; then
  ssh $SSH_OPTS "ubuntu@$mip" "grep -q 'Stage 4 check: PASSED' ~/$MAIN_BASE/runs/$MAIN_RUN/REPORT_STAGE4.md" \
    || { echo "the main run's REPORT_STAGE4.md on amel-filesystem is missing or not PASSED: nothing launched"; exit 1; }
  say "main run $MAIN_RUN: Stage 4 PASSED (checked on amel-filesystem through the main instance)"
else
  say "main instance is $mst: the helper checks the main run's Stage 4 report itself at its start"
fi
read -r ITYPE PRICE < <(api available $A100_TYPES)
[[ "$ITYPE" != none ]] || { echo "$A100_TYPES has no capacity in us-east-1 right now: nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
echo
echo "This launches HELPER w$N: $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: jobs claimed on amel-filesystem next to the main run $MAIN_RUN (arm C, multi-task, arm D, ResNet-18"
echo "first; arms A/B last and from the end). No time limit; it terminates itself when no job is left to claim, on a"
echo "fatal failure, or after 60 min without progress. It writes STOP into the main run once arms A and B are complete."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-gate12-w$N")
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
rs() {
  local rc t
  for t in 1 2 3 4 5 6; do
    $SSH "$@"; rc=$?
    [[ $rc != 255 ]] && return $rc
    say "  SSH connection failed (attempt $t of 6); retrying in 20 s"; sleep 20
  done
  return 255
}
rr() {
  local t
  for t in 1 2 3 4; do eval "$@" && return 0; say "  copy failed (attempt $t of 4); retrying in 20 s"; sleep 20; done
  return 1
}

# ---------------------------------------------------------------- 4. upload (helper folder only) and verify
RH=$(rs 'echo $HOME') || abort "remote home"
rs "test -f ~/$REMOTE_DATA/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz" || abort "ALPTDG images not found on amel-filesystem ($REMOTE_DATA)"
rs "grep -q 'Stage 4 check: PASSED' ~/$MAIN_BASE/runs/$MAIN_RUN/REPORT_STAGE4.md" || abort "main run's REPORT_STAGE4.md not PASSED / not found"
rs "ls ~/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth >/dev/null 2>&1 || find ~/amel-filesystem -path '*BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth' | grep -q ." \
  || abort "nnU-Net checkpoints not found on amel-filesystem"
[[ "$REMOTE_BASE" == */gate12w ]] || abort "internal: helper upload target is not gate12w ($REMOTE_BASE)"
RS="rsync -a --delete --exclude __pycache__ -e \"ssh $SSH_OPTS\""
rs "mkdir -p ~/$REMOTE_BASE/code/kit ~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1 ~/$REMOTE_BASE/inputs ~/$REMOTE_BASE/runs ~/$REMOTE_BASE/claims" || abort "mkdir"
rr $RS --exclude PREFLIGHT_rehearsal "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_BASE/code/kit/" || abort "upload kit"
rr $RS "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/" || abort "upload project"
rr rsync -a -e \"ssh $SSH_OPTS\" "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" \
  "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1/" || abort "upload plans"
rr $RS "$I/" "ubuntu@$IP:~/$REMOTE_BASE/inputs/" || abort "upload inputs"
out=$(rs "cd ~/$REMOTE_BASE/inputs && sha256sum -c --quiet SHA256SUMS_inputs" 2>&1); rc=$?
if [[ $rc == 255 ]]; then abort "SSH connection lost during the checksum check (6 attempts)"; fi
if [[ $rc != 0 ]]; then echo "$out" | head -20; abort "inputs checksum differs on the instance (files listed above)"; fi
rr scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" ">/dev/null" && rs "chmod 600 ~/.lambda_env" || abort "API key copy"
say "code, pre-registration, lock and inputs uploaded to $REMOTE_BASE and verified (the main run's folders untouched)"

# ---------------------------------------------------------------- 5. start the helper
ENVS="INSTANCE_ID=$IID G12_LAUNCH_EPOCH=$LAUNCH_EPOCH G12_PRICE=$PRICE G12_INSTANCE_TYPE=$ITYPE G12_BASE=$RH/$REMOTE_BASE \
G12_PRIMARY=$RH/$MAIN_BASE/runs/$MAIN_RUN G12_CLAIMS=$RH/$REMOTE_BASE/claims G12_WORKER_ID=w$N"
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s g12 \"env $ENVS bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID > ~/g12_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the helper"
sleep 30
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" || abort "the helper did not start (see ~/g12/runs/$RUN_ID/logs/run.log on the instance)"
rs "tail -4 ~/g12/runs/$RUN_ID/logs/run.log" 2>/dev/null
trap - INT TERM
bash "$KIT_LOCAL/mac/mac_agent_gate12.sh" install "$RUN_ID" \
  && say "Mac copy job for helper w$N installed ($AGENT_LABEL, every 30 min while the Mac is awake)" \
  || say "Mac copy job not installed (the helper is not affected)"
echo
echo "STARTED helper w$N. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID. You can close the Mac now."
echo "  status of all instances:  bash $KIT_LOCAL/mac/status_all_gate12.sh"
echo "  status of this helper:    SESSION_FILE=$SESSION_FILE bash $KIT_LOCAL/mac/status_gate12.sh"
echo "  emergency stop (helper):  SESSION_FILE=$SESSION_FILE REMOTE_BASE=$REMOTE_BASE bash $KIT_LOCAL/mac/stop_gate12.sh"
echo "  results + merged reports: bash $KIT_LOCAL/mac/results_gate12.sh"
