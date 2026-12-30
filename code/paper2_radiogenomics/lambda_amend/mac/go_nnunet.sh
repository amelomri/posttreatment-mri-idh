#!/usr/bin/env bash
# LAUNCH amendment A, the independent nnU-Net (you run this yourself, ONLY after the amendment is frozen and approved).
#   UPLOAD_ONLY=1 bash ~/paper2_radiogenomics/lambda_amend/mac/go_nnunet.sh   step 1: cheapest instance, uploads the data
#        (594 preprocessed training cases 16.2 GB + 231 additional raw cases 4.3 GB; files already there are skipped),
#        verifies the checksums on amel-filesystem, then terminates the instance
#   bash ~/paper2_radiogenomics/lambda_amend/mac/go_nnunet.sh                 step 2: one A100 (gpu_1x_a100_sxm4,
#        <= $1.99/h): uploads code, inputs and Paper 1's code, checks the data, starts nnunet/run_nnunet.sh detached
#        (dataset 905, training 1,000 epochs "all" fold, development masks, QC, copy, self-termination)
# Never uploads or reads a held-out, PDGM or UCSD-PTGBM file (upload lists: lambda_amend/nnunet/lists).
set -uo pipefail
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
I="$BUNDLE/inputs"; L="$KIT_LOCAL/nnunet/lists"; NB=amel-filesystem/paper2/amend
SESSION_FILE=$MAC_RESULTS/.session_nnunet

# ---------------------------------------------------------------- 1. Mac checks
grep -q "NNUNET REHEARSAL PASSED" "$KIT_LOCAL/PREFLIGHT_AMEND.md" 2>/dev/null || { echo "PREFLIGHT_AMEND.md: no NNUNET REHEARSAL PASSED"; exit 1; }
[[ -f "$I/amend_lock.json" && -f "$I/PREREGISTRATION_amend_frozen.md" ]] || { echo "amendment not frozen (mac/freeze_amendment.sh)"; exit 1; }
( cd "$I" && shasum -a 256 -c --quiet SHA256SUMS_inputs ) || { echo "inputs checksum differs"; exit 1; }
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify || { echo "code or inputs changed since the freeze"; exit 1; }
P1C=~/paper_cmig/run_kit/tools/code/brats_pipeline; P1N=~/paper_cmig/run_kit/tools/nnUNet-master_copy
PRE=~/brats_preprocessed/Dataset902_BraTS2024Post/nnUNetPlans_3d_fullres; ADD=~/training_data_additional
for d in "$P1C" "$P1N" "$PRE" "$ADD"; do [[ -d "$d" ]] || { echo "missing $d"; exit 1; }; done
check_running "$SESSION_FILE" || exit 1             # pass c of B (eligible-fold masks) may run in parallel
if [[ -n "${UPLOAD_ONLY:-}" ]]; then read -r ITYPE PRICE < <(api cheapest); else read -r ITYPE PRICE < <(api available $A100_TYPES); fi
[[ "$ITYPE" != none ]] || { echo "no capacity in us-east-1 right now: nothing launched"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h: nothing launched"; exit 1; }
RUN_ID="nnunet_$(date +%Y%m%d_%H%M)"
echo
if [[ -n "${UPLOAD_ONLY:-}" ]]; then
  echo "UPLOAD ONLY: $ITYPE (\$$PRICE/h) to copy 20.5 GB to amel-filesystem ($NB/nnunet_data); terminated after the check."
else
  echo "Amendment A: $ITYPE (\$$PRICE/h), run $RUN_ID: dataset 905 (825 cases), training 1,000 epochs (about 17-22 h),"
  echo "development masks + QC, copy, self-termination (stuck rule: 60 min without a new training-log line)."
fi
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "nothing launched"; exit 0; }

# ---------------------------------------------------------------- 2. launch
IID=$(api launch "$ITYPE" "paper2-amend-nnunet") ; [[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
printf "INSTANCE_ID=%s\nRUN_ID=%s\nITYPE=%s\nPRICE=%s\nLAUNCH_EPOCH=%s\n" "$IID" "$RUN_ID" "$ITYPE" "$PRICE" "$(date +%s)" > "$SESSION_FILE"
STARTED=""
abort() { say "FAILED: $1 -> terminating $IID"; api terminate "$IID"; exit 1; }
trap '[[ -z "$STARTED" ]] && abort "interrupted"' INT TERM
say "launched $IID; waiting until it is active"
IP=""; for i in $(seq 1 60); do read -r s ip _ _ < <(api instance "$IID"); [[ "$s" == active && "$ip" != - ]] && { IP=$ip; break; }; sleep 15; done
[[ -n "$IP" ]] || abort "not active after 15 min"
echo "IP=$IP" >> "$SESSION_FILE"
for i in $(seq 1 30); do ssh $SSH_OPTS "ubuntu@$IP" true 2>/dev/null && break; sleep 10; done
rs() { ssh $SSH_OPTS "ubuntu@$IP" "$@"; }
up() { for t in 1 2 3 4; do rsync -a --partial -e "ssh $SSH_OPTS" "$@" && return 0; say "  upload retry $t"; sleep 20; done; return 1; }
rs "mkdir -p ~/$NB/nnunet_data/pre902_594 ~/$NB/nnunet_data/additional_231 ~/$NB/code ~/$NB/inputs ~/$NB/paper1_code" || abort "mkdir"
say "data upload (files already on amel-filesystem are skipped)"
up --files-from="$L/upload_preprocessed_594.txt" "$PRE/" "ubuntu@$IP:~/$NB/nnunet_data/pre902_594/" || abort "upload 594"
up --files-from="$L/upload_additional_231.txt" "$ADD/" "ubuntu@$IP:~/$NB/nnunet_data/additional_231/" || abort "upload 231"
scp $SSH_OPTS "$L/SHA256SUMS_preprocessed_594" "$L/SHA256SUMS_additional_231" "ubuntu@$IP:/tmp/" >/dev/null || abort "lists"
rs "cd ~/$NB/nnunet_data/pre902_594 && sha256sum -c --quiet /tmp/SHA256SUMS_preprocessed_594 && cd ../additional_231 && sha256sum -c --quiet /tmp/SHA256SUMS_additional_231" \
  || abort "data checksums on amel-filesystem"
say "data on amel-filesystem verified (1782 + 1155 files)"
if [[ -n "${UPLOAD_ONLY:-}" ]]; then STARTED=1; say "upload done: terminating $IID"; api terminate "$IID"; exit 0; fi
up --delete --exclude __pycache__ "$KIT_LOCAL/" "ubuntu@$IP:~/$NB/code/kit/" || abort "kit"
up --exclude __pycache__ "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "ubuntu@$IP:~/$NB/code/paper2_radiogenomics/" || abort "project"
rs "mkdir -p ~/$NB/code/paper2_radiogenomics/models/nnunet_v1" && up "$PROJECT_LOCAL/models/nnunet_v1/plans.json" \
  "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" "ubuntu@$IP:~/$NB/code/paper2_radiogenomics/models/nnunet_v1/" || abort "plans"
up --delete --exclude __pycache__ "$P1C" "ubuntu@$IP:~/$NB/paper1_code/" || abort "Paper 1 code"
up --delete --exclude __pycache__ --exclude .git "$P1N/" "ubuntu@$IP:~/$NB/paper1_code/nnUNet-master/" || abort "nnU-Net fork"
up --delete "$I/" "ubuntu@$IP:~/$NB/inputs/" || abort "inputs"
rs "cd ~/$NB/inputs && sha256sum -c --quiet SHA256SUMS_inputs" || abort "inputs checksum on the instance"
rs "test -f ~/amel-filesystem/paper2/gate0/data/UCSF-ALPTDG/PID0001/PID0001_time1_t1.nii.gz" || abort "development images not found"
scp $SSH_OPTS ~/.lambda_env "ubuntu@$IP:~/.lambda_env" >/dev/null && rs "chmod 600 ~/.lambda_env" || abort "API key"
rs "tmux new-session -d -s nn \"env INSTANCE_ID=$IID bash ~/$NB/code/kit/nnunet/run_nnunet.sh $RUN_ID\"" || abort "start"
STARTED=1; trap - INT TERM
sleep 30
rs "pgrep -f '[r]un_nnunet.sh $RUN_ID' >/dev/null"; rc=$?
if [[ $rc == 255 ]]; then say "SSH lost after the start: the instance is NOT terminated (the run terminates itself)"; exit 2; fi
[[ $rc == 0 ]] || abort "the run did not start (~/nn/logs/run.log on the instance)"
echo
echo "STARTED. Instance $IID ($ITYPE, \$$PRICE/h), run $RUN_ID. You can close the Mac."
echo "  progress:  ssh $SSH_OPTS ubuntu@$IP 'tail -3 ~/nn/logs/run.log; tail -2 ~/nn/results/Dataset905_IndepPost/*/fold_all/training_log_*.txt'"
echo "  running?:  $PY_MAC $API_PY instances"
echo "  first epoch: bash $KIT_LOCAL/mac/status_all_amend.sh about 45 min after this launch should show \"FIRST EPOCH COMPLETED\";"
echo "               if it does not by 75 min, send the status output (the run stops itself if training fails)."
