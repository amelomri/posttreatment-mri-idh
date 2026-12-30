#!/usr/bin/env bash
# LAUNCH L2 (you run this yourself, one command per instance): Phase A of the final evaluation (blind; no IDH or
# molecular label anywhere on Lambda) on gpu_1x_a100_sxm4 instances with amel-filesystem.
#   bash ~/paper2_radiogenomics/lambda_final/mac/go_final.sh main        first: uploads the frozen code and inputs once
#   bash ~/paper2_radiogenomics/lambda_final/mac/go_final.sh helper 1    then helper 1 and helper 2 (same run)
#   bash ~/paper2_radiogenomics/lambda_final/mac/go_final.sh helper 2
# Every instance: gpu_1x_a100_sxm4 ONLY. If that type has no capacity, the instance is not launched (never another
# type); a helper that cannot start is simply absent (the jobs are shared through the claims folder).
# Steps: Mac checks (final lock = code + inputs + Gate 0 kit; amendment lock; inputs checksums; UCSD paths filled) ->
# running instances (main: none at all; helper: only this run's) -> capacity and price -> you type yes (billing
# starts) -> launch with amel-filesystem -> main: upload code and inputs (checksums verified on the instance); helper:
# verify the uploaded code and inputs -> API key copied (600; used only for self-termination) -> run_final.sh started
# in tmux. Then on the instance: A0 gate (any failure stops it before any held-out or external file is read), claims,
# self-termination. If anything fails after the launch and before the run starts, the instance is terminated at once.
set -uo pipefail
source "$(dirname "$0")/../config.sh"
ROLE="${1:-}"; N="${2:-}"
case "$ROLE" in
  main) WID=main ;;
  helper) [[ "$N" == 1 || "$N" == 2 ]] || { echo "usage: go_final.sh main | helper 1 | helper 2"; exit 1; }; WID="w$N" ;;
  *) echo "usage: go_final.sh main | helper 1 | helper 2"; exit 1 ;;
esac
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
SF=$(session_file "$WID")

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
I="$BUNDLE/inputs"
[[ -f "$I/final_lock.json" ]] || { echo "no final_lock.json in $I (code freeze not done): launch refused"; exit 1; }
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs differ from SHA256SUMS_inputs: launch refused"; exit 1; }
FIN_INPUTS="$I" FIN_KIT="$KIT_LOCAL" FIN_G0_KIT="$PROJECT_LOCAL/lambda_gate0" PYTHONPATH="$KIT_LOCAL:$PROJECT_LOCAL/lambda_amend" \
  "$PY_MAC" -m fin.lock --verify || { echo "the code, inputs or Gate 0 kit changed since the freeze: launch refused"; exit 1; }
G12_INPUTS="$AMEND_BUNDLE/inputs" PYTHONPATH="$PROJECT_LOCAL/lambda_amend" "$PY_MAC" -m g12.lock --verify \
  || { echo "the frozen amendment kit differs from its lock: launch refused"; exit 1; }
"$PY_MAC" - "$I/final_scans.csv" <<'EOF' || { echo "final_scans.csv has empty image paths (UCSD paths not filled in after L1): launch refused"; exit 1; }
import csv, sys
rows = list(csv.DictReader(open(sys.argv[1])))
bad = [r["scan_id"] for r in rows if any(not r[k] for k in ("t1n", "t1c", "t2w", "t2f", "expert_mask"))]
sys.exit(1 if bad or not rows else 0)
EOF
say "Mac checks passed (final lock, amendment lock, inputs, paths)"

# ---------------------------------------------------------------- 2. running instances; run id
running=$(api instances 2>&1) || { echo "Lambda API not reachable: nothing launched"; exit 1; }
if [[ "$WID" == main ]]; then
  [[ -z "$running" ]] || { echo "instances already on your Lambda account:"; echo "$running"; echo "nothing launched (main starts only when no instance runs)"; exit 1; }
  RUN_ID="final_$(date +%Y%m%d_%H%M)"
else
  M=$(session_file main)
  [[ -f "$M" ]] || { echo "no main session ($M): launch the main instance first"; exit 1; }
  RUN_ID=$(grep '^RUN_ID=' "$M" | cut -d= -f2); MID=$(grep '^INSTANCE_ID=' "$M" | cut -d= -f2)
  read -r mst _ _ _ < <(api instance "$MID")
  [[ "$mst" == active ]] || { echo "the main instance $MID is $mst: helper not launched"; exit 1; }
  ours=$(for w in "${WORKERS[@]}"; do f=$(session_file "$w"); [[ -f "$f" ]] && grep -q "^RUN_ID=$RUN_ID$" "$f" && grep '^INSTANCE_ID=' "$f" | cut -d= -f2; done)
  others=$(echo "$running" | awk -v ok="$ours" 'BEGIN { n = split(ok, a, "\n"); for (i = 1; i <= n; i++) k[a[i]] = 1 } NF && !($1 in k)')
  [[ -z "$others" ]] || { echo "instances running that are not part of run $RUN_ID:"; echo "$others"; echo "nothing launched"; exit 1; }
  if [[ -f "$SF" ]] && grep -q "^RUN_ID=$RUN_ID$" "$SF"; then
    read -r hst _ _ _ < <(api instance "$(grep '^INSTANCE_ID=' "$SF" | cut -d= -f2)")
    [[ "$hst" == active || "$hst" == booting ]] && { echo "helper $WID of run $RUN_ID is already $hst: nothing launched"; exit 1; }
  fi
fi
read -r T PRICE < <(api available "$ITYPE")
if [[ "$T" != "$ITYPE" ]]; then
  echo "$ITYPE has no capacity in us-east-1 right now: $WID NOT launched (no other GPU type is ever used)."
  [[ "$WID" != main ]] && echo "The run continues without this helper; you may try again later (same command)."
  exit 1
fi
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched"; exit 1; }
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem, as $WID of run $RUN_ID. Billing starts now."
echo "Phase A (blind): A0 gate, then masks, conditions, inference and radiomics through the shared claims folder."
echo "No time limit; the stuck-run guard stops the instance after 60 min without progress. The instance terminates"
echo "itself when nothing is left for it (main: after PHASE_A is written and copied to this Mac, or 30 min later)."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-final-$WID")
[[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
printf "INSTANCE_ID=%s\nRUN_ID=%s\nLAUNCH_EPOCH=%s\nPRICE=%s\nITYPE=%s\nWID=%s\n" "$IID" "$RUN_ID" "$LAUNCH_EPOCH" "$PRICE" "$ITYPE" "$WID" > "$SF"
abort() {
  say "FAILED after the launch: $1 -> terminating $IID"
  api terminate "$IID"
  echo "STATE=terminated_by_go_script ($1)" >> "$SF"
  exit 1
}
trap 'abort "interrupted"' INT TERM
say "launched $IID; waiting until it is active (2-10 min)"
IP=""
for i in $(seq 1 60); do
  read -r st ip ty fs < <(api instance "$IID")
  say "  status=$st ip=$ip"
  if [[ "$st" == active && "$ip" != - ]]; then IP=$ip; break; fi
  [[ "$st" == terminated || "$st" == gone ]] && abort "instance $st while booting"
  sleep 15
done
[[ -n "$IP" ]] || abort "not active after 15 min"
[[ "$ty" == "$ITYPE" ]] || abort "instance type $ty is not $ITYPE"
[[ "$fs" == *amel-filesystem* ]] || abort "amel-filesystem not attached"
echo "IP=$IP" >> "$SF"
SSH="ssh $SSH_OPTS ubuntu@$IP"
for i in $(seq 1 30); do $SSH true 2>/dev/null && break; sleep 10; done
$SSH true || abort "no SSH"
GPU=$($SSH "nvidia-smi --query-gpu=name --format=csv,noheader" 2>/dev/null | head -1)
[[ "$GPU" == *A100-SXM4-40GB* ]] || abort "GPU is '$GPU', not A100-SXM4-40GB"

# ---------------------------------------------------------------- 4. data present; code and inputs
$SSH "test -d ~/amel-filesystem/paper2/gate0/data/UCSF-ALPTDG && test -d ~/amel-filesystem/paper2/final/ucsd_ptgbm \
      && test -f ~/amel-filesystem/paper2/amend/inputs/amend_lock.json \
      && test -f ~/amel-filesystem/paper2/amend/nnunet_runs/nnunet_20261204_2303/model/fold_all/checkpoint_final.pth \
      && test -f ~/amel-filesystem/brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_0/checkpoint_final.pth" \
  || abort "data, amendment inputs or nnU-Net checkpoints not found on amel-filesystem"
B="~/$REMOTE_B"
if [[ "$WID" == main ]]; then
  $SSH "test -e $B/shared_$RUN_ID" && abort "shared_$RUN_ID already exists (a new run needs a new claims folder)"
  RS="rsync -a --delete --exclude __pycache__ --exclude '*.pyc' --exclude .DS_Store -e \"ssh $SSH_OPTS\""
  $SSH "mkdir -p $B/code/kit $B/code/amend_kit $B/code/gate0_kit $B/code/paper2_radiogenomics/models/nnunet_v1 $B/inputs $B/runs" || abort "mkdir"
  eval $RS "$KIT_LOCAL/" "ubuntu@$IP:$B/code/kit/" || abort "upload kit"
  eval $RS "$PROJECT_LOCAL/lambda_amend/" "ubuntu@$IP:$B/code/amend_kit/" || abort "upload amendment kit"
  eval $RS "$PROJECT_LOCAL/lambda_gate0/" "ubuntu@$IP:$B/code/gate0_kit/" || abort "upload Gate 0 kit"
  eval $RS "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "ubuntu@$IP:$B/code/paper2_radiogenomics/" || abort "upload project"
  eval rsync -a -e \"ssh $SSH_OPTS\" "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" \
    "ubuntu@$IP:$B/code/paper2_radiogenomics/models/nnunet_v1/" || abort "upload plans"
  eval $RS "$I/" "ubuntu@$IP:$B/inputs/" || abort "upload inputs"
fi
# every instance: the code it will run is the frozen code (final lock re-computed on the instance's copy, Python 3)
$SSH "cd $B/inputs && sha256sum -c --quiet SHA256SUMS_inputs" || abort "inputs checksum differs on the instance"
LOCAL_SUM=$(cd "$KIT_LOCAL" && find fin configs remote mac -type f \( -name '*.py' -o -name '*.yaml' -o -name '*.sh' -o -name '*.txt' \) | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256 | cut -c1-64)
REMOTE_SUM=$($SSH "cd $B/code/kit && find fin configs remote mac -type f \( -name '*.py' -o -name '*.yaml' -o -name '*.sh' -o -name '*.txt' \) | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-64")
[[ "$LOCAL_SUM" == "$REMOTE_SUM" ]] || abort "the kit on amel-filesystem differs from the frozen kit on this Mac"
scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" >/dev/null && $SSH "chmod 600 ~/.lambda_env" || abort "API key copy"
say "code and inputs verified on the instance (A0 re-verifies both locks before anything else)"

# ---------------------------------------------------------------- 5. start the detached run
$SSH "pgrep -f '[r]un_final.sh $RUN_ID' >/dev/null" && abort "a run is already running on the instance"
CMD="env INSTANCE_ID=$IID bash $B/code/kit/remote/run_final.sh $RUN_ID $ROLE $WID"
$SSH "if command -v tmux >/dev/null; then tmux new-session -d -s fin \"$CMD\"; \
      else setsid nohup $CMD > ~/fin_nohup.log 2>&1 < /dev/null & fi" || abort "could not start the run"
sleep 30
$SSH "pgrep -f '[r]un_final.sh $RUN_ID' >/dev/null" || abort "the run did not start (see ~/fin/logs/run.log on the instance)"
$SSH "tail -3 ~/fin/logs/run.log" 2>/dev/null
trap - INT TERM
echo
echo "STARTED: $WID of run $RUN_ID on $IID ($ITYPE, \$$PRICE/h)."
echo "  status:            bash $KIT_LOCAL/mac/status_final.sh"
echo "  copy to the Mac:   bash $KIT_LOCAL/mac/watch_final.sh   (keeps the Mac copy; the main instance waits for it)"
echo "  emergency stop:    bash $KIT_LOCAL/mac/stop_final.sh [all | main | w1 | w2]"
