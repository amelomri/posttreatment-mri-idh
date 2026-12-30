#!/usr/bin/env bash
# LAUNCH (you run this yourself, ONLY after the amendment is frozen): amendment B, deterministic re-inference of the
# development deep-model analyses (arm A, arm C, robust, imaging-only; one A100), started detached; self-terminating.
#   bash ~/paper2_radiogenomics/lambda_amend/mac/go_amend.sh
#       pass c, ELIGIBLE-FOLD masks (expert, automatic, corrections, region ablation; about 2-3 h); does not depend on
#       amendment A: may run in parallel with the nnU-Net instance (session .session)
#   INDEP_RUN=<nnunet run id> bash ~/paper2_radiogenomics/lambda_amend/mac/go_amend.sh
#       pass d, INDEPENDENT masks, after A (expert + independent mask + corrections; about 1.5-2 h; session .session_indep)
# Each comparison uses the probabilities of one pass; the expert condition is in both passes (cross-check).
#   RESUME=<run id> bash .../go_amend.sh      continue an earlier run from amel-filesystem (finished jobs skipped)
# Steps: Mac checks (pre-flight passed, lock matches the code, inputs checksums) -> nothing running on Lambda ->
# A100 availability in us-east-1 (gpu_1x_a100_sxm4 only, config.sh) -> you type yes (billing starts) -> launch with
# amel-filesystem -> upload code, pre-registration, lock and inputs (checksums verified on the instance) -> API key
# copied (permissions 600; used only for self-termination) -> run started in tmux (nohup if tmux is missing).
# If anything fails after the launch, the instance is terminated at once (it is never left idle).
set -uo pipefail
[[ -n "${INDEP_RUN:-}" ]] && export SESSION_FILE=~/paper2_amend_results/.session_indep AGENT_LABEL=com.paper2.amendsync.indep
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
grep -q "0 FAILED" "$KIT_LOCAL/PREFLIGHT_AMEND.md" 2>/dev/null || { echo "PREFLIGHT_AMEND.md does not say 0 FAILED: launch refused"; exit 1; }
I="$BUNDLE/inputs"
[[ -f "$I/amend_lock.json" && -f "$I/PREREGISTRATION_amend_frozen.md" ]] || { echo "no frozen pre-registration / lock in $I (mac/freeze_amend.sh)"; exit 1; }
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs checksum differs: launch refused"; exit 1; }
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify || { echo "the code or inputs changed since the freeze: launch refused"; exit 1; }
say "Mac checks passed (pre-flight, lock, inputs)"

# ---------------------------------------------------------------- 2. nothing running, A100 available
check_running "$SESSION_FILE" || exit 1
read -r ITYPE PRICE < <(api available $A100_TYPES)
[[ "$ITYPE" != none ]] || { echo "$A100_TYPES has no capacity in us-east-1 right now: nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
MAXH=$(grep -E '^ *max_hours:' "$KIT_LOCAL/configs/amend.yaml" | awk '{print $2}')
MAXC=$(grep -E '^ *max_cost_usd:' "$KIT_LOCAL/configs/amend.yaml" | awk '{print $2}')
LIMH=$(python3 -c "import sys; h, c = '$MAXH', '$MAXC'; v = min(float(h) if h not in ('', 'null') else 9e9, float(c) / $PRICE if c not in ('', 'null') else 9e9); print('none' if v > 1e8 else round(v, 1))")
if [[ -n "${RESUME:-}" ]]; then RUN_ID="$RESUME"; else RUN_ID="amend${INDEP_RUN:+indep}_$(date +%Y%m%d_%H%M)"; fi
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: amendment B, deterministic re-inference, $( [[ -n "${INDEP_RUN:-}" ]] && echo "INDEPENDENT masks of $INDEP_RUN" || echo "ELIGIBLE-FOLD masks" ) (arm A, arm C, robust, imaging-only; development patients only)."
echo "The instance terminates itself when finished, on a fatal failure, or after 60 min without progress (time limit:"
echo "$LIMH). Estimate: PREFLIGHT_AMEND.md."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-amend")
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
RH=$(rs 'echo $HOME') || abort "remote home"
P2="$RH/amel-filesystem/paper2"
G12R="$P2/gate12/runs/gate12_20261130_1451"
ROOTS=$(rs "ls -d $G12R $P2/gate12w/runs/gate12_20261130_1451_w* $P2/stage6/runs/stage6_20261202_2025 $P2/stage6w/runs/stage6_20261202_2025_w* 2>/dev/null | paste -sd: -") || abort "model folders"
for v in armA armC robust imaging_only; do
  n=$(rs "for r in \$(echo $ROOTS | tr : ' '); do ls \$r/jobs/train__${v}__true__f*_s*/best.pt 2>/dev/null; done | sed 's|.*/jobs/||' | sort -u | wc -l") || abort "check of $v"
  [[ "$(echo $n)" == 15 ]] || abort "$v checkpoints on amel-filesystem: $n of 15"
done
n=$(rs "ls $G12R/masks/*/auto.nii.gz 2>/dev/null | wc -l") || abort "check of the Stage 4 masks"
[[ "$(echo $n)" == 188 ]] || abort "Stage 4 automatic masks on amel-filesystem: $n of 188"
say "arm A, arm C, robust and imaging-only checkpoints (15 each) and Stage 4 masks (188) found on amel-filesystem"
IND=""
CLAIMS="$P2/amend/claims"                          # pass c (its record of post__detinf DONE stays there)
if [[ -n "${INDEP_RUN:-}" ]]; then                 # pass d: amendment A finished, its masks (+ the expert condition)
  rs "test -f $P2/amend/nnunet_runs/$INDEP_RUN/masks_indep/DONE_indep" || abort "independent masks of $INDEP_RUN not found"
  IND="G12_INDEP_MASKS=$P2/amend/nnunet_runs/$INDEP_RUN/masks_indep"
  say "independent-model masks of $INDEP_RUN included"
  # fix of 2026-12-05: pass d has its OWN claims folder (one per run id). With the shared folder, pass d (run
  # amendindep_20261205_0828) found pass c's post__detinf/DONE, skipped its only job and was stopped after 60 min.
  CLAIMS="$P2/amend/claims_$RUN_ID"
  [[ -n "${RESUME:-}" ]] || ! rs "test -e $CLAIMS/post__detinf/DONE" || abort "$CLAIMS already marks post__detinf DONE"
  say "pass d claims folder: $CLAIMS (separate from pass c)"
fi
ENVS="INSTANCE_ID=$IID G12_LAUNCH_EPOCH=$LAUNCH_EPOCH G12_PRICE=$PRICE G12_INSTANCE_TYPE=$ITYPE G12_ROLE=detinf \
G12_WORKER_ID=detinf G12_CLAIMS=$CLAIMS G12_MODEL_ROOTS=$ROOTS G12_STAGE4_MASKS=$G12R/masks CUBLAS_WORKSPACE_CONFIG=:4096:8 $IND"
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null" && abort "a run $RUN_ID is already running on the instance"
rs "if command -v tmux >/dev/null; then tmux new-session -d -s g12 \"env $ENVS bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID\"; \
      else env $ENVS setsid nohup bash ~/$REMOTE_BASE/code/kit/remote/run.sh $RUN_ID > ~/g12_nohup.log 2>&1 < /dev/null & fi" \
  || abort "could not start the run"
sleep 30
rs "pgrep -f '[r]emote/run.sh $RUN_ID' >/dev/null"; rc=$?
if [[ $rc == 255 ]]; then      # SSH lost AFTER the start: the run is detached and terminates itself; do not kill it
  trap - INT TERM
  say "SSH to the instance lost after the start; the instance is NOT terminated (the run runs detached and terminates"
  say "itself at the end, on a failure or after 60 min without progress). Check from a working network:"
  say "  ~/venvs/gate12/bin/python $KIT_LOCAL/mac/lambda_api.py instances     and     bash $KIT_LOCAL/mac/status_all_amend.sh"
  exit 2
fi
[[ $rc == 0 ]] || abort "the run did not start (see ~/g12/runs/$RUN_ID/logs/run.log on the instance)"
rs "tail -4 ~/g12/runs/$RUN_ID/logs/run.log" 2>/dev/null
trap - INT TERM
# ---------------------------------------------------------------- 6. copy to the Mac every 30 min while it is awake
bash "$KIT_LOCAL/mac/mac_agent_amend.sh" install "$RUN_ID" \
  && say "Mac copy job installed (every 30 min while the Mac is awake; removes itself at the end)" \
  || say "Mac copy job not installed (the run is not affected; use fetch_amend.sh)"
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID. You can close the Mac now."
echo "  parallel jobs and estimated end time: shown by status_amend.sh about 30-60 min after the start"
SF=""; [[ -n "${INDEP_RUN:-}" ]] && SF="SESSION_FILE=$SESSION_FILE "
echo "  status:          ${SF}bash $KIT_LOCAL/mac/status_amend.sh       (all amendment instances: status_all_amend.sh)"
echo "  fetch results:   ${SF}bash $KIT_LOCAL/mac/fetch_amend.sh"
echo "  emergency stop:  ${SF}bash $KIT_LOCAL/mac/stop_amend.sh"
