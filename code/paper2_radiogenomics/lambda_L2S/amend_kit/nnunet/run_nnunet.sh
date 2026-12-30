#!/usr/bin/env bash
# Amendment A, ON THE INSTANCE (started by mac/go_nnunet.sh in tmux): the independent nnU-Net, one A100, detached.
#   bash run_nnunet.sh <run id>
# 1. environments: Paper 1's nnU-Net environment (system torch + its nnU-Net fork, as Paper 1's prediction env) and the
#    pinned Paper 2 environment (masks); 2. checksums of the uploaded data; 3. dataset 905 (825 cases; prepare_dataset.py);
# 4. training (train_all.py: Paper 1 launcher, nnUNetTrainer_BratsV1, "all" fold, 1,000 epochs); stopped as soon as
#    checkpoint_final.pth is written (nnU-Net's own end-of-training "validation" would only re-predict the training cases);
#    stuck rule: no new line in the training log for 60 min -> FAILURE; 5. masks of the 380 development examinations
#    (g12.masks_indep) + QC; 6. copy to amel-filesystem (checksums), self-termination. Any failure: FAILURE.md, copy,
#    termination. Rehearsal on the Mac: NN_REHEARSAL=1 (no setup, 2+2 cases, stand-in training, dry termination).
set -uo pipefail
RUN_ID="${1:?run id}"
BASE="${NN_BASE:-$HOME/amel-filesystem/paper2/amend}"
LOCAL="${NN_LOCAL:-$HOME/nn}"
PERSIST="$BASE/nnunet_runs/$RUN_ID"
KIT="$BASE/code/kit"; P1="$BASE/paper1_code"; DATA="$BASE/nnunet_data"
mkdir -p "$LOCAL/logs" "$PERSIST"
LOG="$LOCAL/logs/run.log"
exec > >(tee -a "$LOG") 2>&1
say() { echo "===== $(date '+%F %T') $*"; }
export nnUNet_raw="$LOCAL/raw" nnUNet_preprocessed="$LOCAL/pre" nnUNet_results="$LOCAL/results"
export nnUNet_extTrainer="$P1/brats_pipeline/nnunet_trainers" PYTHONWARNINGS="ignore::FutureWarning"
MODEL="$nnUNet_results/Dataset905_IndepPost/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres"

copy_out() {
  say "copy to amel-filesystem"
  mkdir -p "$PERSIST/model" "$PERSIST/masks_indep"
  [[ -d "$MODEL" ]] && rsync -a --exclude 'checkpoint_latest.pth' --exclude 'checkpoint_best.pth' "$MODEL/" "$PERSIST/model/"
  [[ -d "$LOCAL/masks_indep" ]] && rsync -a "$LOCAL/masks_indep/" "$PERSIST/masks_indep/"
  rsync -a "$LOCAL/logs/" "$PERSIST/logs/"
  ( cd "$PERSIST" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 shasum -a 256 > SHA256SUMS \
    && shasum -a 256 -c --quiet SHA256SUMS ) && say "copy verified" || say "COPY NOT VERIFIED"
}
terminate() {
  echo "$(date '+%F %T') terminating: $1" | tee -a "$PERSIST/TERMINATION.txt"
  if [[ "${NN_REHEARSAL:-}" == 1 ]]; then echo "DRY RUN: the Lambda API would now terminate ${INSTANCE_ID:-?}" | tee -a "$PERSIST/TERMINATION.txt"; return; fi
  source "$HOME/.lambda_env"
  for i in 1 2 3 4 5; do
    r=$(curl -s -m 30 -u "$K:" https://cloud.lambdalabs.com/api/v1/instance-operations/terminate \
         -H "Content-Type: application/json" -d "{\"instance_ids\":[\"$INSTANCE_ID\"]}")
    echo "terminate response: $r"; [[ "$r" == *terminated_instances* ]] && break; sleep 30
  done
}
fail() {
  say "FAILED: $1"
  { echo "# FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo; echo '```'; tail -150 "$LOG"; echo '```'; } > "$LOCAL/logs/FAILURE.md"
  [[ -n "${TRAIN_PID:-}" ]] && kill -- -"$TRAIN_PID" 2>/dev/null
  copy_out; echo "$(date '+%F %T') exit_code=1 $1" > "$PERSIST/RUN_DONE"; terminate "$1"; exit 1
}
say "run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?}"

# ---------------------------------------------------------------- 1. environments
if [[ "${NN_REHEARSAL:-}" == 1 ]]; then
  NPY="${NN_PY:?}"; GPY="${NN_PY:?}"; DEV=cpu
else
  rm -rf "$LOCAL/code"; mkdir -p "$LOCAL/code"; cp -a "$P1/brats_pipeline" "$P1/nnUNet-master" "$LOCAL/code/" || fail "Paper 1 code copy"
  export nnUNet_extTrainer="$LOCAL/code/brats_pipeline/nnunet_trainers"
  python3 -m venv --system-site-packages "$LOCAL/nnenv" || fail "nnU-Net venv"
  "$LOCAL/nnenv/bin/pip" install -q -U pip && "$LOCAL/nnenv/bin/pip" install -q -e "$LOCAL/code/nnUNet-master" "numpy<2" \
    "monai==1.5.1" edt nibabel || fail "nnU-Net environment"
  NPY="$LOCAL/nnenv/bin/python"; DEV=cuda; P1="$LOCAL/code"
  bash "$KIT/remote/setup_env.sh" "$LOCAL/g12venv" "$LOCAL/logs" || fail "Paper 2 environment"
  GPY="$LOCAL/g12venv/bin/python"
fi
export PYTHONPATH="$P1/nnUNet-master:$P1"
"$NPY" -c "import nnunetv2, torch; print('nnunetv2', nnunetv2.__file__, '| torch', torch.__version__, '| cuda', torch.cuda.is_available())" \
  || fail "nnU-Net import"

# ---------------------------------------------------------------- 2. data checksums
( cd "$DATA/pre902_594" && shasum -a 256 -c --quiet "$KIT/nnunet/lists/SHA256SUMS_preprocessed_594" ) || fail "preprocessed 594: checksums"
( cd "$DATA/additional_231" && shasum -a 256 -c --quiet "$KIT/nnunet/lists/SHA256SUMS_additional_231" ) || fail "additional 231: checksums"
say "data verified (594 preprocessed training cases, 231 additional raw cases)"

# ---------------------------------------------------------------- 3. dataset 905
if [[ ! -f "$nnUNet_preprocessed/Dataset905_IndepPost/dataset.json" ]]; then
  "$NPY" "$KIT/nnunet/prepare_dataset.py" --pre902 "$DATA/pre902_594" --add "$DATA/additional_231" \
    --plans "$KIT/nnunet/plans_825.json" --lists "$KIT/nnunet/lists" \
    --processes "${NN_PROCS:-24}" ${NN_LIMIT:+--limit $NN_LIMIT} || fail "dataset preparation"
fi

# ---------------------------------------------------------------- 4. training
say "training: nnUNetTrainer_BratsV1, 3d_fullres, fold all, ${NN_EPOCHS:-1000} epochs"
if [[ "${NN_REHEARSAL:-}" == 1 && -n "${NN_FAKE_CKPT:-}" ]]; then        # rehearsal: stand-in training
  "$NPY" "$KIT/nnunet/train_all.py" --epochs 1 --device cpu --check || fail "trainer check"
  ( mkdir -p "$MODEL/fold_all"; sleep 5; echo "stand-in" > "$MODEL/fold_all/training_log_rehearsal.txt"
    cp "$nnUNet_preprocessed/Dataset905_IndepPost/nnUNetPlans.json" "$MODEL/plans.json"
    cp "$nnUNet_preprocessed/Dataset905_IndepPost/dataset.json" "$MODEL/dataset.json"
    cp "$NN_FAKE_CKPT" "$MODEL/fold_all/checkpoint_final.pth"; sleep 600 ) &
else
  ( exec setsid "$NPY" "$KIT/nnunet/train_all.py" --device "$DEV" > "$LOCAL/logs/train.log" 2>&1 ) &
fi
TRAIN_PID=$!
last=$(date +%s); FIRST=""
T0=$(date +%s)
say "waiting for the first epoch (unpacking + first iteration + 250 iterations; usually 5-15 min)"
while true; do
  sleep "${NN_POLL:-60}"
  if [[ -f "$MODEL/fold_all/checkpoint_final.pth" ]]; then
    sleep 30; kill -- -"$TRAIN_PID" 2>/dev/null; kill "$TRAIN_PID" 2>/dev/null
    say "checkpoint_final.pth written: training finished (end-of-training re-prediction of the training cases skipped)"
    break
  fi
  kill -0 "$TRAIN_PID" 2>/dev/null || fail "training ended without checkpoint_final.pth (logs/train.log)"
  tl=$(ls -t "$MODEL"/fold_all/training_log_*.txt 2>/dev/null | head -1)
  [[ -n "$tl" ]] && last=$(stat -c %Y "$tl" 2>/dev/null || stat -f %m "$tl")
  if [[ -z "$FIRST" && -n "$tl" ]] && grep -q "Epoch time:" "$tl"; then      # first epoch completed (fix of 2026-12-04)
    FIRST=1
    et=$(grep -m1 "Epoch time:" "$tl" | sed "s/.*Epoch time: //")
    tl0=$(grep -m1 ": train_loss" "$tl" | sed "s/.*train_loss //")
    say "FIRST EPOCH COMPLETED (epoch 1 of ${NN_EPOCHS:-1000}: epoch time $et, train_loss $tl0; $(( ($(date +%s) - T0) / 60 )) min after the training start)"
    echo "$(date '+%F %T') first epoch completed: epoch time $et, train_loss $tl0" > "$PERSIST/FIRST_EPOCH_DONE"
    rsync -a "$LOCAL/logs/" "$PERSIST/logs/" 2>/dev/null
  fi
  (( $(date +%s) - last > ${NN_STUCK_MIN:-60} * 60 )) && fail "stuck: no new line in the training log for ${NN_STUCK_MIN:-60} min"
  if (( $(date +%s) % 1800 < ${NN_POLL:-60} )); then
    rsync -a "$MODEL/" "$PERSIST/model_partial/" 2>/dev/null; rsync -a "$LOCAL/logs/" "$PERSIST/logs/"; fi
done

# ---------------------------------------------------------------- 5. development masks + QC
say "masks of the development examinations (independent model, final checkpoint, no TTA)"
export G12_KIT="$KIT" G12_PROJECT="$BASE/code/paper2_radiogenomics" G12_INPUTS="$BASE/inputs" \
       G12_DATA="${G12_DATA:-$HOME/amel-filesystem/paper2/gate0/data}" G12_RUN="$LOCAL/g12run"
( cd "$KIT" && PYTHONPATH="$KIT" "$GPY" -m g12.masks_indep --model "$MODEL" --out "$LOCAL/masks_indep" ) || fail "development masks"
"$GPY" - "$LOCAL/masks_indep/qc_indep.csv" <<'PY' || fail "mask QC"
import sys, pandas as pd
q = pd.read_csv(sys.argv[1])
d = pd.to_numeric(q.dice_whole_vs_expert, errors="coerce")
print(f"QC: {len(q)} examinations, passed {int(q.qc_pass.sum())}, whole-lesion Dice vs expert median {d.median():.3f} "
      f"(IQR {d.quantile(.25):.3f}-{d.quantile(.75):.3f})")
sys.exit(0 if len(q) and q.labels_ok.all() else 1)
PY

# ---------------------------------------------------------------- 6. end
copy_out
echo "$(date '+%F %T') exit_code=0 run finished" > "$PERSIST/RUN_DONE"
terminate "run finished"
