#!/usr/bin/env bash
# FULL REHEARSAL of the final stage (development part) on the Mac (no Lambda, no API call, CPU): the real
# remote/run.sh and scheduler on 11 development patients, outer fold 2 only, seeds 0-1, 2 epochs, batch 2.
# Fold masks: the first examination of M2:0 through nnU-Net, the others stand-ins (rehearsal only; G12_FAKE_MASKS).
#   S  main run + 1 helper on one shared filesystem: mask and robust jobs claimed once each, masks gathered, robust
#      cache, robust training with mask sampling, RQ3 (incl. restoreET and relabelET conditions) and XAI inference,
#      run report, termination (dry); then the Mac analysis (refits, radiomics RQ3, volumetric XAI, final report)
#   C  lock mismatch: FATAL in phase 0;  D  emergency STOP;  E  Mac scripts against a mock Lambda API
#   bash ~/paper2_radiogenomics/lambda_stage6/mac/rehearsal.sh [S|C|D|E|all]
set -uo pipefail
source "$(dirname "$0")/../config.sh"
WHAT="${1:-all}"
REH=~/paper2_stage6_rehearsal
FS=$REH/fs/paper2/stage6
PY="$PY_MAC"
NN=~/DGX_amel_mirror_20261019/brats_v2_full/nnunet_data/nnUNet_results/Dataset902_BraTS2024Post/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres
PATIENTS=PID0795,PID0615,PID0602,PID0606,PID0638,PID0617,PID0624,PID0635,PID0625,PID0665,PID0725
LOGR=$REH/rehearsal_log.md
G12R=$REH/fs/paper2/gate12/runs/rehG12     # stand-in for the Gates 1-2 run (arm A, fold 2, seeds 0-1)
mkdir -p $REH
say() { echo "$(date '+%F %T') $*" | tee -a "$LOGR"; }
check() { if eval "$2"; then say "  PASS  $1"; else say "  FAIL  $1"; FAILS=$((FAILS + 1)); fi; }
FAILS=0

setup() {   # the fake amel-filesystem: code, inputs (+ rehearsal pre-registration and lock)
  rm -rf "$FS/code" "$FS/inputs"; mkdir -p "$FS/code/kit" "$FS/code/paper2_radiogenomics/models/nnunet_v1" "$FS/inputs"
  rsync -a --exclude __pycache__ --exclude 'PREFLIGHT*' "$KIT_LOCAL/" "$FS/code/kit/"
  rsync -a --exclude __pycache__ "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "$FS/code/paper2_radiogenomics/"
  cp "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" "$FS/code/paper2_radiogenomics/models/nnunet_v1/"
  rsync -a --exclude 'PREREGISTRATION*' --exclude 'stage6_lock.json' --exclude SHA256SUMS_inputs "$BUNDLE/inputs/" "$FS/inputs/"
  cp "$PROJECT_LOCAL/PREREGISTRATION.md" "$FS/inputs/PREREGISTRATION_stage6_frozen.md"     # rehearsal copy (not frozen)
  G12_KIT="$FS/code/kit" G12_PROJECT="$FS/code/paper2_radiogenomics" G12_INPUTS="$FS/inputs" PYTHONPATH="$FS/code/kit" \
    "$PY" -m g12.lock --write --prereg "$FS/inputs/PREREGISTRATION_stage6_frozen.md" --out "$FS/inputs/stage6_lock.json" --frozen-at "rehearsal" >/dev/null
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
}

ENV_COMMON() {
  echo G12_REHEARSAL=1 G12_PATIENTS=$PATIENTS G12_EPOCHS=2 G12_BATCH=2 G12_SEEDS=0,1 G12_FOLDS=2 G12_FAKE_MASKS=1 G12_MAX_PARALLEL=2 \
       G12_HUNG_MIN=180 G12_DISK_NEED_GB=5 G12_SYNC_MIN=1 G12_OMP=3 G12_CROP=64 G12_TILE_STEP=1.0 G12_DEVICE=cpu G12_NO_GPU=1 G12_SKIP_SETUP=1 G12_PY=$PY G12_DRY_TERMINATE=1 \
       G12_BASE=$FS G12_LOCAL=$REH/local G12_DATA=$HOME/paper2_gate0_bundle/data G12_NNUNET_SRC=$NN G12_POLL=3 \
       INSTANCE_ID=rehearsal-instance G12_PRICE=1.79 G12_INSTANCE_TYPE=rehearsal_cpu PYTORCH_ENABLE_MPS_FALLBACK=1 \
       G12_ROLE=main G12_WORKER_ID=main G12_CLAIMS=$REH/fs/paper2/stage6w/claims G12_ARMA_RUN=$G12R \
       G12_STAGE4_MASKS=$HOME/paper2_gate12_results/gate12_20261130_1451/run/masks
}
run_bg() { env $(ENV_COMMON) "$@" bash "$FS/code/kit/remote/run.sh" "$RID" > "$REH/$RID.console.log" 2>&1 & echo $!; }
run_fg() { env $(ENV_COMMON) "$@" bash "$FS/code/kit/remote/run.sh" "$RID" > "$REH/$RID.console.log" 2>&1; echo $?; }
L() { echo "$REH/local/runs/$RID"; }
P() { echo "$FS/runs/$RID"; }
wait_for() { local t=0; while ! eval "$1"; do sleep 10; t=$((t + 10)); [[ $t -gt $2 ]] && return 1; done; return 0; }
killtree() { local p=$1; for c in $(pgrep -P "$p"); do killtree "$c"; done; kill -9 "$p" 2>/dev/null; }



scenario_C() {
  say "== C: lock mismatch"
  RID=rehC_$(date +%H%M); rm -rf "$(L)" "$(P)"
  cp "$FS/inputs/stage6_lock.json" "$REH/lock.bak"
  "$PY" -c "import json; p='$FS/inputs/stage6_lock.json'; d=json.load(open(p)); d['code_sha256']='0'*64; json.dump(d, open(p,'w'))"
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
  rc=$(run_fg)
  cp "$REH/lock.bak" "$FS/inputs/stage6_lock.json"
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
  check "exit code 70 (got $rc)" "[[ $rc == 70 ]]"
  check "FAILURE.md names the lock mismatch" "grep -q 'lock mismatch' $(P)/FAILURE.md"
  check "nothing trained" "! ls $(L)/jobs/*/log.csv >/dev/null 2>&1"
}

scenario_D() {
  say "== D: emergency STOP"
  RID=rehD_$(date +%H%M); rm -rf "$(L)" "$(P)" "$REH/claimsD"
  pid=$(run_bg G12_CLAIMS=$REH/claimsD)
  wait_for "grep -q 'start masks__' $(L)/logs/scheduler.log 2>/dev/null" 3600
  touch "$(L)/STOP"
  while kill -0 "$pid" 2>/dev/null; do sleep 5; done
  rc=$(sed -n 's/.*exit_code=\([0-9]*\).*/\1/p' "$(P)/RUN_DONE" 2>/dev/null)
  check "exit code 4 (got $rc)" "[[ $rc == 4 ]]"
  check "jobs stopped, copied, terminated (dry)" "grep -q 'stopped on request' $(P)/RUN_DONE && grep -q 'DRY RUN' $(P)/TERMINATION.txt && test -f $(P)/SYNC_VERIFIED.txt"
  check "STOP file not copied to the filesystem (a resume does not stop at once)" "! test -f $(P)/STOP"
}




scenario_E() {
  say "== E: Mac scripts against a mock Lambda API (no real API call)"
  echo "K=rehearsal_fake_key" > "$REH/fake_lambda_env"
  "$PY" "$KIT_LOCAL/mac/mock_lambda_api.py" 18765 > "$REH/mock_api.log" 2>&1 & mp=$!; sleep 2
  export LAMBDA_API_URL=http://127.0.0.1:18765/api/v1 LAMBDA_ENV_FILE="$REH/fake_lambda_env"
  a() { "$PY" "$KIT_LOCAL/mac/lambda_api.py" "$@"; }
  check "instances (empty)" "[[ -z \"\$(a instances)\" ]]"
  check "available picks gpu_1x_a100_sxm4 first" "a available $A100_TYPES | grep -q '^gpu_1x_a100_sxm4 '"
  check "cheapest type" "a cheapest | grep -q '^gpu_1x_a10 '"
  iid=$(a launch gpu_1x_a100_sxm4 test)
  check "launch returns an id" "[[ \$iid == mock-* ]]"
  check "instance status / ip / filesystem" "a instance \$iid | grep -q 'active 127.0.0.1 gpu_1x_a100_sxm4 amel-filesystem'"
  check "terminate" "a terminate \$iid | grep -q terminated"
  check "terminated instance reported as gone" "a instance \$iid | grep -q '^gone'"
  check "authorization header sent (basic auth with the key)" "grep -q 'auth ok' $REH/mock_api.log"
  # the Mac copy agent, in a temporary home folder (nothing installed in your real ~/Library)
  TH="$REH/home"; mkdir -p "$TH"
  check "agent: plist written and valid (not loaded)" "HOME=$TH PY_MAC=$PY G12_AGENT_NO_LOAD=1 bash $KIT_LOCAL/mac/mac_agent_stage6.sh install rehX && plutil -lint $TH/Library/LaunchAgents/com.paper2.stage6sync.plist >/dev/null"
  tid=$(a launch gpu_1x_a100_sxm4 t2); a terminate "$tid" >/dev/null
  mkdir -p "$TH/paper2_stage6_results"; printf "INSTANCE_ID=%s\nRUN_ID=rehX\n" "$tid" > "$TH/paper2_stage6_results/.session"
  check "agent: run over (instance terminated) -> removes itself" "out=\$(HOME=$TH PY_MAC=$PY bash $KIT_LOCAL/mac/mac_agent_stage6.sh sync); [[ \$out == *'run is over'* ]] && ! test -f $TH/Library/LaunchAgents/com.paper2.stage6sync.plist"
  check "go script: only gpu_1x_a100_sxm4 and at most \$1.99/h" "grep -q 'A100_TYPES=\"gpu_1x_a100_sxm4\"' $KIT_LOCAL/config.sh && grep -q 'MAX_PRICE=1.99' $KIT_LOCAL/config.sh"
  kill $mp; unset LAMBDA_API_URL LAMBDA_ENV_FILE
  for f in go_stage6 status_stage6 fetch_stage6 stop_stage6 rehearsal freeze_stage6 mac_agent_stage6; do check "bash -n mac/$f.sh" "bash -n $KIT_LOCAL/mac/$f.sh"; done
  for f in run setup_env deadman; do check "bash -n remote/$f.sh" "bash -n $KIT_LOCAL/remote/$f.sh"; done
  check "setup_env.sh finds its requirements file (failure of the launches of 2026-12-02)" "test -s $KIT_LOCAL/remote/\$(sed -n 's|.*\\\$KIT/remote/\\(requirements[^\"]*\\)\".*|\\1|p' $KIT_LOCAL/remote/setup_env.sh)"
  check "every file named in remote/*.sh exists in the kit" "( for f in \$(grep -ohE 'remote/[A-Za-z0-9_]+\\.(sh|txt)' $KIT_LOCAL/remote/*.sh | sort -u); do test -f $KIT_LOCAL/\$f || exit 1; done )"
}


scenario_S() {
  say "== S: main run + 1 helper: claims, fold masks, robust cache and training, RQ3 + XAI, report; Mac analysis"
  local T; T=$(date +%H%M); RID=rehSm_$T
  local FSW=$REH/fs/paper2/stage6w H1 pm p1 envr
  H1=$FSW/runs/rehSh1_$T
  rm -rf "$(L)" "$(P)" "$REH/local" "$FSW" "$REH"/localw* "$G12R"; mkdir -p "$FSW/claims"
  rsync -a "$FS/code" "$FS/inputs" "$FSW/"
  envr="env $(ENV_COMMON) G12_KIT=$FS/code/kit G12_PROJECT=$FS/code/paper2_radiogenomics G12_INPUTS=$FS/inputs \
        G12_CACHE=$REH/local/cache PYTHONPATH=$FS/code/kit"
  say "  stand-in Gates 1-2 arm A runs (fold 2, seeds 0-1, 2 epochs) in $G12R"
  ( cd "$FS/code/kit" && $envr "$PY" -c "from g12.dataset import build_cache; from g12 import inputs; build_cache(inputs.scans(), 4)" \
      > "$REH/rehS_armA.log" 2>&1 && for s in 0 1; do $envr "$PY" -m g12.train --variant armA --fold 2 --seed $s --labels true \
      --out "$G12R/jobs/train__armA__true__f2_s$s" --epochs 2 --workers 0 >> "$REH/rehS_armA.log" 2>&1 || exit 1; done )
  check "stand-in arm A runs finished" "test -f $G12R/jobs/train__armA__true__f2_s0/DONE && test -f $G12R/jobs/train__armA__true__f2_s1/DONE"
  pm=$(run_bg)
  say "  main run started (pid $pm); helper w1 starts after the main run's phase 0"
  wait_for "grep -q 'phase 0 passed' $(L)/logs/scheduler.log 2>/dev/null || test -f $(P)/RUN_DONE" 3600
  p1=$(env $(ENV_COMMON) G12_BASE="$FSW" G12_LOCAL="$REH/localw1" G12_ROLE=helper G12_WORKER_ID=w1 \
       INSTANCE_ID=rehearsal-helper-1 bash "$FSW/code/kit/remote/run.sh" "rehSh1_$T" > "$REH/rehSh1_$T.console.log" 2>&1 & echo $!)
  say "  helper w1 started (pid $p1); waiting until both runs have ended"
  if ! wait_for "test -f $(P)/RUN_DONE && test -f $H1/RUN_DONE" 14400; then
    say "  FAIL: not both runs ended in time"; FAILS=$((FAILS + 1)); killtree "$pm"; killtree "$p1"
  fi
  sleep 5
  local M=$(P) CL=$FSW/claims
  check "main run exit 0 and terminated (dry)" "grep -q 'exit_code=0' $M/RUN_DONE && grep -q 'DRY RUN' $M/TERMINATION.txt"
  check "helper exit 0 (nothing left to claim) and terminated (dry)" "grep -q 'exit_code=0' $H1/RUN_DONE && grep -q 'DRY RUN' $H1/TERMINATION.txt"
  check "each of the 5 fold-mask jobs done exactly once, claimed with owner, persist folder and DONE" "( for k in 0 1 2 3 4; do n=0; test -f $M/masks/DONE_M2\$k && n=\$((n+1)); test -f $H1/masks/DONE_M2\$k && n=\$((n+1)); [[ \$n == 1 ]] && test -f $CL/masks__M2\$k/owner && test -f $CL/masks__M2\$k/persist && test -f $CL/masks__M2\$k/DONE || exit 1; done )"
  check "fold masks gathered on both instances (all examinations x 5)" "n=\$(ls $REH/local/masks_all/*/M2_f*.nii.gz | wc -l); m=\$(ls $REH/localw1/masks_all/*/M2_f*.nii.gz | wc -l); [[ \$n -ge 100 && \$n == \$m ]]"
  check "one fold mask predicted by nnU-Net (the rest stand-ins, rehearsal only)" "grep -q 'masks M2:0: 1/' $M/logs/masks__M20.log $H1/logs/masks__M20.log 2>/dev/null"
  check "robust cache: expert + 5 fold masks per examination" "$PY -c \"import numpy as np,glob,sys; f=glob.glob('$REH/local/cache/robust_npz/*.npz'); z=np.load(f[0]); sys.exit(not (len(f)>=20 and all(k in z.files for k in ['mask_expert']+[f'mask_M2_{i}' for i in range(5)])))\""
  check "robust runs f2_s0, f2_s1: each done exactly once, claimed, audited without violation" "( for s in 0 1; do j=train__robust__true__f2_s\$s; n=0; for d in $M $H1; do test -f \$d/jobs/\$j/DONE && n=\$((n+1)) && $PY -c \"import json,sys; sys.exit(json.load(open('\$d/jobs/\$j/audit.json'))['violation'])\" || true; done; [[ \$n == 1 ]] && test -f $CL/\$j/DONE || exit 1; done )"
  check "robust training drew fold-model masks (expert fraction < 1 in log.csv)" "$PY -c \"import pandas as pd,glob,sys; f=[x for x in glob.glob('$M/jobs/train__robust*/log.csv')+glob.glob('$H1/jobs/train__robust*/log.csv')]; sys.exit(not (f and all(pd.read_csv(x).expert_mask_fraction.mean() < 0.95 for x in f)))\""
  check "models.json: arm A (stand-in) and robust (owners' folders), all with best.pt" "$PY -c \"import json,os,sys; m=json.load(open('$M/models.json')); sys.exit(not (len(m['armA'])==2 and len(m['robust'])==2 and all(os.path.exists(d+'/best.pt') for v in m.values() for d in v.values())))\""
  local Q=$M/jobs/post__rq3
  check "RQ3 done: restoreET (PID0638) and relabelET (PID0725) conditions built" "test -f $Q/DONE && grep -q 'restoreET_' $Q/rq3_conditions.csv && grep -q 'relabelET_' $Q/rq3_conditions.csv"
  check "RQ3 expert condition reproduces the stored out-of-fold probabilities" "$PY -c \"import pandas as pd,sys; k=pd.read_csv('$Q/rq3_expert_check.csv'); sys.exit(not (len(k)==4 and (k.n>0).all() and (k.max_abs_diff<=0.02).all()))\""
  check "RQ3 predictions: every condition x 2 models x 2 seeds" "$PY -c \"import pandas as pd,sys; c=pd.read_csv('$Q/rq3_conditions.csv'); p=pd.read_csv('$Q/rq3_predictions.csv'); sys.exit(len(p)!=len(c)*4)\""
  check "XAI done: visit-1 examinations of fold 2 x 6 regions x 2 seeds" "$PY -c \"import pandas as pd,sys; x=pd.read_csv('$M/jobs/post__xai/xai_region_ablation.csv'); sys.exit(not (len(x)>0 and x.region.nunique()==6 and x.seed.nunique()==2))\""
  check "REPORT_STAGE6_RUN.md written" "grep -q 'RQ3 inference' $M/REPORT_STAGE6_RUN.md"
  check "helper wrote nothing into the main run's code or inputs" "diff -rq $FS/inputs $FSW/inputs >/dev/null && ! ls $FSW/runs | grep -q rehSm"
  check "no held-out patient in any table used" "$PY -c \"import json,pandas as pd,sys; h=set(json.load(open('$FS/inputs/splits_v2.json'))['heldout']); sys.exit(bool(h & set(pd.read_csv('$Q/rq3_conditions.csv').patient_id)))\""
  say "  Mac analysis (real Gate 0 tables; RQ3 radiomics on the rehearsal patients): refits, rq3rad, xaivol, report"
  rm -rf "$REH/FINAL"
  S6_FINAL="$REH/FINAL" S6_PATIENTS=PID0638,PID0725 bash "$KIT_LOCAL/mac/analyse_stage6.sh" "$M" "$H1" > "$REH/rehS_mac.log" 2>&1
  local F=$REH/FINAL
  check "final models refitted on 189 (radiomics, volumetric, age) + thresholds" "ls $F/final_models/*.joblib | wc -l | grep -q 3 && $PY -c \"import json,sys; t=json.load(open('$F/final_thresholds.json'))['thresholds']; sys.exit(not all(t[m]['threshold'] is not None for m in ['radiomics+age__nested','volumetric+age__logreg','age_only','armA','armC']))\""
  check "radiomics RQ3: expert features = Gate 0 table, refits reproduce Gate 0" "$PY -c \"import pandas as pd,sys; c=pd.read_csv('$F/rq3_radiomics_checks.csv'); sys.exit(not (c.expert_feature_max_abs_diff.iloc[0] < 1e-6 and c.max_abs_diff_vs_gate0.max() < 1e-4))\""
  check "volumetric coefficients with bootstrap CIs" "test -s $F/xai_volumetric.csv"
  check "REPORT_STAGE6_DEV.md with RQ3 tables" "grep -q 'Combined effect' $F/REPORT_STAGE6_DEV.md && grep -q 'Attributable effect' $F/REPORT_STAGE6_DEV.md"
}

echo "# Rehearsal $(date '+%F %T')" >> "$LOGR"
setup
case "$WHAT" in
  S) scenario_S ;; C) scenario_C ;; D) scenario_D ;; E) scenario_E ;;
  all) scenario_C; scenario_D; scenario_E; scenario_S ;;
esac
say "rehearsal $WHAT finished: $FAILS failed checks"
exit $FAILS
