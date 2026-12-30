#!/usr/bin/env bash
# LAUNCH ONE INSTANCE (Amel runs this herself, once per instance; nothing launches without "yes"):
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/go_ablation.sh A1          (plan: A1, A2, A3 on 3 instances)
#   bash .../go_ablation.sh A1,A3        fallback: this instance does A1, then A3 (claims shared: nothing runs twice)
#   RESUME=<run id> bash .../go_ablation.sh A1     continue an earlier run (finished fits kept; G12_SKIP_REHEARSAL=1
#                                                   skips the rehearsal of the resumed session)
# Steps: Mac checks (CPU checks passed, frozen amendment, lock = code, inputs checksums) -> running instances listed
# -> gpu_1x_a100_sxm4 available in us-east-1 at <= $1.99/h -> you type yes (billing starts) -> launch with
# amel-filesystem -> development images, nnU-Net checkpoints and both automatic mask sets found on amel-filesystem ->
# code, frozen amendment, lock and inputs uploaded (checksums verified on the instance) -> run started in tmux:
# REHEARSAL first (about 10 min), the full queue only if it passed.
# The run NEVER terminates the instance. When it is done: copyback_ablation.sh (SHA-256 checked on the Mac), then
# terminate_ablation.sh. Only if this script fails BEFORE the run has started (no result exists yet) does it terminate
# the instance it has just launched, so that it is not left idle.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
V="${1:?usage: go_ablation.sh A1|A2|A3|A1,A3|A1,A2,A3}"
for x in $(echo "$V" | tr ',' ' '); do [[ "$x" =~ ^A[123]$ ]] || { echo "unknown ablation $x (A1, A2, A3)"; exit 1; }; done
TAG=$(tag_of "$V")
SESSION_FILE="$MAC_RESULTS/.session_$TAG"
REMOTE_BASE="$CAMP_BASE/$TAG"

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
grep -q "ALL CHECKS PASSED" "$KIT_LOCAL/CHECKS_ABLATION.md" 2>/dev/null || { echo "CHECKS_ABLATION.md does not say ALL CHECKS PASSED: launch refused"; exit 1; }
I="$BUNDLE/inputs"
[[ -f "$I/ablation_lock.json" && -f "$I/AMENDMENT_ablation_frozen.md" ]] || { echo "no frozen amendment / lock in $I (mac/freeze_ablation.sh)"; exit 1; }
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs checksum differs: launch refused"; exit 1; }
G12_INPUTS="$I" G12_KIT="$KIT_LOCAL" G12_PROJECT="$PROJECT_LOCAL" "$PY_MAC" -I -B -c "import sys; sys.path.insert(0, '$KIT_LOCAL'); from g12.lock import main; sys.argv = ['lock', '--verify']; main()" \
  || { echo "the code or inputs changed since the freeze: launch refused"; exit 1; }
if [[ -z "${RESUME:-}" && -f "$SESSION_FILE" ]] && ! grep -q '^STATE=terminated' "$SESSION_FILE"; then
  source "$SESSION_FILE"; read -r st _ _ _ < <(api instance "$INSTANCE_ID")
  [[ "$st" == terminated || "$st" == gone ]] || { echo "instance $INSTANCE_ID of $TAG is still $st (run $RUN_ID): nothing launched"; exit 1; }
fi
say "Mac checks passed (CPU checks, frozen amendment, lock, inputs)"

# ---------------------------------------------------------------- 2. running instances, A100 available
running=$(api instances) || { echo "Lambda API not reachable: nothing launched"; exit 1; }
if [[ -n "$running" ]]; then
  echo "instances already running on Lambda (other ablation instances are expected in the parallel plan):"; echo "$running"
  read -r -p "Launch one more instance anyway? Type yes: " ok2; [[ "$ok2" == yes ]] || { echo "cancelled"; exit 0; }
fi
read -r ITYPE PRICE < <(api available $A100_TYPES)
[[ "$ITYPE" != none ]] || { echo "$A100_TYPES has no capacity in us-east-1 right now: nothing launched; try later (ABLATION_PREP.md, fallback)"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
if [[ -n "${RESUME:-}" ]]; then RUN_ID="$RESUME"; else RUN_ID="abl${TAG}_$(date +%Y%m%d_%H%M)"; fi
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now and continues until YOU"
echo "terminate the instance (the run never terminates it)."
echo "Run $RUN_ID: ablations $V (15 fits each, then the two deterministic passes); campaign $CAMPAIGN."
echo "Rehearsal first (about 10 min); then about 11 h per ablation (ABLATION_PREP.md)."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-abl-$TAG")
[[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
printf "INSTANCE_ID=%s\nRUN_ID=%s\nLAUNCH_EPOCH=%s\nPRICE=%s\nITYPE=%s\nVARIANTS=%s\nREMOTE_BASE=%s\n" \
  "$IID" "$RUN_ID" "$LAUNCH_EPOCH" "$PRICE" "$ITYPE" "$V" "$REMOTE_BASE" > "$SESSION_FILE"
abort() {   # only BEFORE the run has started: no result exists yet
  say "FAILED before the run started: $1 -> terminating $IID (no result exists yet)"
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
  for t in 1 2 3 4 5 6; do $SSH "$@"; rc=$?; [[ $rc != 255 ]] && return $rc; say "  SSH failed (attempt $t of 6); retrying in 20 s"; sleep 20; done
  return 255
}
rr() { local t; for t in 1 2 3 4; do eval "$@" && return 0; say "  copy failed (attempt $t of 4); retrying in 20 s"; sleep 20; done; return 1; }

# ---------------------------------------------------------------- 4. data on amel-filesystem, upload and verify
rs "test -f ~/$REMOTE_DATA/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz" || abort "ALPTDG images not found on amel-filesystem ($REMOTE_DATA)"
rs "ls ~/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth >/dev/null 2>&1 || find ~/amel-filesystem -path '*BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth' | grep -q ." \
  || abort "nnU-Net checkpoints not found on amel-filesystem"
n=$(rs "ls ~/$STAGE4_RUN/masks/*/auto.nii.gz 2>/dev/null | wc -l") || abort "check of the Stage 4 masks"
[[ "$(echo $n)" == 188 ]] || abort "Stage 4 automatic masks on amel-filesystem: $n of 188"
rs "test -f ~/$INDEP_RUN/masks_indep/DONE_indep" || abort "independent nnU-Net masks not found ($INDEP_RUN/masks_indep)"
n=$(rs "ls ~/$INDEP_RUN/masks_indep/*/indep.nii.gz 2>/dev/null | wc -l") || abort "check of the independent masks"
[[ "$(echo $n)" == 380 ]] || abort "independent masks on amel-filesystem: $n of 380"
say "development images, nnU-Net checkpoints, Stage 4 masks (188) and independent masks (380) found on amel-filesystem"
RS="rsync -a --delete --exclude __pycache__ -e \"ssh $SSH_OPTS\""
rs "mkdir -p ~/$REMOTE_BASE/code/kit ~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1 ~/$REMOTE_BASE/inputs ~/$REMOTE_BASE/runs ~/$CAMP_BASE/claims" || abort "mkdir"
rr $RS --exclude CHECKS_ABLATION_work "$KIT_LOCAL/" "ubuntu@$IP:~/$REMOTE_BASE/code/kit/" || abort "upload kit"
rr $RS "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/" || abort "upload project copy"
rr rsync -a -e \"ssh $SSH_OPTS\" "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" \
  "ubuntu@$IP:~/$REMOTE_BASE/code/paper2_radiogenomics/models/nnunet_v1/" || abort "upload plans"
rr $RS "$I/" "ubuntu@$IP:~/$REMOTE_BASE/inputs/" || abort "upload inputs"
out=$(rs "cd ~/$REMOTE_BASE/inputs && sha256sum -c --quiet SHA256SUMS_inputs" 2>&1); rc=$?
[[ $rc == 255 ]] && abort "SSH lost during the checksum check"
[[ $rc == 0 ]] || { echo "$out" | head -20; abort "inputs checksum differs on the instance"; }
say "code, frozen amendment, lock and inputs uploaded and verified (no API key is copied to the instance)"

# ---------------------------------------------------------------- 5. start the detached run
RH=$(rs 'echo $HOME') || abort "remote home"
ENVS="G12_BASE=$RH/$REMOTE_BASE INSTANCE_ID=$IID G12_LAUNCH_EPOCH=$LAUNCH_EPOCH G12_PRICE=$PRICE G12_INSTANCE_TYPE=$ITYPE \
G12_ABL_VARIANTS=$V G12_CLAIMS=$RH/$CAMP_BASE/claims G12_WORKER_ID=$TAG G12_STAGE4_MASKS=$RH/$STAGE4_RUN/masks \
G12_INDEP_MASKS=$RH/$INDEP_RUN/masks_indep ${G12_SKIP_REHEARSAL:+G12_SKIP_REHEARSAL=1}"
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s abl \"env $ENVS bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID > ~/abl_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the run"
sleep 30
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null"; rc=$?
if [[ $rc == 255 ]]; then
  trap - INT TERM
  say "SSH lost after the start: the instance is NOT terminated (the run is detached). Check later with status_ablation.sh $V"
  exit 2
fi
[[ $rc == 0 ]] || abort "the run did not start (see ~/g12/runs/$RUN_ID/logs/run.log on the instance)"
trap - INT TERM
rs "tail -3 ~/g12/runs/$RUN_ID/logs/run.log" 2>/dev/null
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID, ablations $V. The Mac can be closed."
echo "  rehearsal result (about 15 min after this):  bash $KIT_LOCAL/mac/status_ablation.sh $V"
echo "  status any time (read-only):                 bash $KIT_LOCAL/mac/status_ablation.sh $V"
echo "  when the status says READY_FOR_COPY:         bash $KIT_LOCAL/mac/copyback_ablation.sh $V"
echo "  then, only after 'VERIFIED':                 bash $KIT_LOCAL/mac/terminate_ablation.sh $V"
echo "  emergency stop (jobs stop, everything saved, instance kept): bash $KIT_LOCAL/mac/stop_ablation.sh $V"
