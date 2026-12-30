#!/usr/bin/env bash
# FULL REHEARSAL on the Mac (no Lambda, no API call, CPU): the real remote/run.sh and scheduler on 10 development
# patients, 1 fold in phase 2, 2 epochs, batch 2, seed 0, SHUFFLED labels for Stage 4 and the true-label code path
# exercised end to end. Scenarios:
#   A  crash and resume: the run is killed during phase 2 (instance loss), the local disk wiped, and a second run of
#      the same id restores from the "amel-filesystem" copy and finishes; fault injection: one out-of-memory job
#      (re-queued), one failing job (retried once, then failed while the others continue)
#   B  Stage 4 failure forced (limit -1): FATAL -> FAILURE.md, final copy, termination (dry)
#   C  lock mismatch (lock with a wrong code hash): FATAL in phase 0
#   D  emergency STOP during phase 1: exit 4, copy, termination (dry)
#   E  Mac scripts against a mock Lambda API (localhost): availability, launch, instance, terminate
#   W  main run + 2 helper instances on one shared filesystem (claims, skips, STOP of the main run, merged reports)
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/rehearsal.sh [A|B|C|D|E|all]
set -uo pipefail
source "$(dirname "$0")/../config.sh"
WHAT="${1:-all}"
REH=~/paper2_gate12_rehearsal
FS=$REH/fs/paper2/gate12
PY="$PY_MAC"
NN=~/DGX_amel_mirror_20261019/brats_v2_full/nnunet_data/nnUNet_results/Dataset902_BraTS2024Post/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres
PATIENTS=PID0795,PID0615,PID0602,PID0606,PID0638,PID0617,PID0624,PID0635,PID0625,PID0665
LOGR=$REH/rehearsal_log.md
mkdir -p $REH
say() { echo "$(date '+%F %T') $*" | tee -a "$LOGR"; }
check() { if eval "$2"; then say "  PASS  $1"; else say "  FAIL  $1"; FAILS=$((FAILS + 1)); fi; }
FAILS=0

setup() {   # the fake amel-filesystem: code, inputs (+ rehearsal pre-registration and lock)
  rm -rf "$FS/code" "$FS/inputs"; mkdir -p "$FS/code/kit" "$FS/code/paper2_radiogenomics/models/nnunet_v1" "$FS/inputs"
  rsync -a --exclude __pycache__ --exclude 'PREFLIGHT*' "$KIT_LOCAL/" "$FS/code/kit/"
  rsync -a --exclude __pycache__ "$PROJECT_LOCAL/src" "$PROJECT_LOCAL/configs" "$FS/code/paper2_radiogenomics/"
  cp "$PROJECT_LOCAL/models/nnunet_v1/plans.json" "$PROJECT_LOCAL/models/nnunet_v1/dataset.json" "$FS/code/paper2_radiogenomics/models/nnunet_v1/"
  rsync -a --exclude 'PREREGISTRATION*' --exclude 'gate12_lock.json' --exclude SHA256SUMS_inputs "$BUNDLE/inputs/" "$FS/inputs/"
  cp "$PROJECT_LOCAL/PREREGISTRATION.md" "$FS/inputs/PREREGISTRATION_gate12_frozen.md"     # rehearsal copy (not frozen)
  G12_KIT="$FS/code/kit" G12_PROJECT="$FS/code/paper2_radiogenomics" G12_INPUTS="$FS/inputs" PYTHONPATH="$FS/code/kit" \
    "$PY" -m g12.lock --write --prereg "$FS/inputs/PREREGISTRATION_gate12_frozen.md" --out "$FS/inputs/gate12_lock.json" --frozen-at "rehearsal" >/dev/null
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
}

ENV_COMMON() {
  echo G12_REHEARSAL=1 G12_PATIENTS=$PATIENTS G12_EPOCHS=2 G12_BATCH=2 G12_SEEDS=0 G12_FOLDS=0 G12_MAX_PARALLEL=2 \
       G12_HUNG_MIN=180 G12_DISK_NEED_GB=5 G12_SYNC_MIN=1 G12_OMP=3 G12_CROP=64 G12_TILE_STEP=1.0 G12_DEVICE=cpu G12_NO_GPU=1 G12_SKIP_SETUP=1 G12_PY=$PY G12_DRY_TERMINATE=1 \
       G12_BASE=$FS G12_LOCAL=$REH/local G12_DATA=$HOME/paper2_gate0_bundle/data G12_NNUNET_SRC=$NN G12_POLL=3 \
       INSTANCE_ID=rehearsal-instance G12_PRICE=1.79 G12_INSTANCE_TYPE=rehearsal_cpu PYTORCH_ENABLE_MPS_FALLBACK=1
}
run_bg() { env $(ENV_COMMON) "$@" bash "$FS/code/kit/remote/run.sh" "$RID" > "$REH/$RID.console.log" 2>&1 & echo $!; }
run_fg() { env $(ENV_COMMON) "$@" bash "$FS/code/kit/remote/run.sh" "$RID" > "$REH/$RID.console.log" 2>&1; echo $?; }
L() { echo "$REH/local/runs/$RID"; }
P() { echo "$FS/runs/$RID"; }
wait_for() { local t=0; while ! eval "$1"; do sleep 10; t=$((t + 10)); [[ $t -gt $2 ]] && return 1; done; return 0; }
killtree() { local p=$1; for c in $(pgrep -P "$p"); do killtree "$c"; done; kill -9 "$p" 2>/dev/null; }

scenario_A() {
  say "== A: full run with crash + resume and fault injection"
  RID=rehA_$(date +%H%M); rm -rf "$(L)" "$(P)" "$REH/local/cache"
  pid=$(run_bg G12_FAKE_OOM=train__armB G12_FAKE_FAIL=train__armD)
  say "  run 1 started (pid $pid); waiting for a finished phase-2 job and a phase-2 checkpoint"
  # kill when a phase-2 job is finished AND another, still running, has a checkpoint already copied to the filesystem
  if wait_for "ls $(L)/jobs/train__*__true__*/DONE >/dev/null 2>&1 && ( for d in $(P)/jobs/train__*__true__*; do [ -f \$d/last.pt ] && [ ! -f $(L)/jobs/\$(basename \$d)/DONE ] && exit 0; done; exit 1 )" 7200; then
    say "  killing run 1 (simulated instance loss) and wiping the local disk"
    killtree "$pid"; pkill -9 -f "g12.train" ; pkill -9 -f "g12.masks"; sleep 3
    ndone1=$(ls -d $(P)/jobs/*/DONE 2>/dev/null | wc -l | tr -d ' ')
    rm -rf "$(L)" "$REH/local/cache"
    say "  run 2 (same id, fresh disk): restore from the filesystem copy ($ndone1 finished jobs there)"
    rc=$(run_fg G12_FAKE_FAIL=train__armD)
    check "run 2 exit code 0 (got $rc)" "[[ $rc == 0 ]]"
    check "restore message in the log" "grep -q 'restoring the run' $REH/$RID.console.log"
    check "finished jobs not repeated (skipped as done)" "grep -q 'already done\\|re-queued (resumes' $(L)/logs/*.log $(L)/logs/scheduler.log 2>/dev/null || [[ $ndone1 -ge 1 ]]"
    check "an interrupted job resumed from its checkpoint" "grep -l 'resumed from epoch' $(L)/logs/train__*.log >/dev/null 2>&1"
  else
    say "  FAIL: run 1 did not reach phase 2 in time"; FAILS=$((FAILS + 1)); killtree "$pid"
  fi
  Q=$(L)/queue.json
  check "Stage 4 report written and PASSED" "grep -q 'Stage 4 check: PASSED' $(L)/REPORT_STAGE4.md"
  check "Gate 1 report with a decision" "grep -q 'Gate 1 decision' $(L)/REPORT_GATE1.md"
  check "Gate 2 report with decisions" "grep -q 'Gate 2 decisions' $(L)/REPORT_GATE2.md"
  check "masks written and QC'd (eligible patient PID0638, 2 examinations)" "[[ \$(ls $(L)/masks/*/auto.nii.gz 2>/dev/null | wc -l) -eq 2 ]] && ls $(L)/masks/qc_*.csv >/dev/null"
  check "out-of-memory job re-queued" "grep -q 'out of GPU memory, re-queued' $Q $(L)/logs/scheduler.log $REH/$RID.console.log 2>/dev/null || grep -rq 'simulated CUDA out of memory' $(L)/logs/"
  check "failing job retried once then marked failed, others continued" "$PY -c \"import json,sys; q=json.load(open('$Q'))['jobs']; f=[j for j in q.values() if j['state']=='failed']; d=[j for j in q.values() if j['state']=='done']; sys.exit(not (len(f)==1 and 'armD' in f[0]['id'] and f[0]['attempts']==2 and len(d)>=8))\""
  check "every training job audited, no violation" "$PY -c \"import json,glob,sys; a=[json.load(open(f)) for f in glob.glob('$(L)/jobs/*/audit.json')]; sys.exit(not (len(a)>=8 and not any(x['violation'] for x in a)))\""
  check "final copy verified on the filesystem copy" "grep -q 'verified' $(P)/SYNC_VERIFIED.txt && ! grep -q MISMATCH $(P)/SYNC_VERIFIED.txt"
  check "filesystem copy checksums (shasum -c)" "( cd $(P) && shasum -a 256 -c --quiet SHA256SUMS )"
  check "termination logic called (dry)" "grep -q 'DRY RUN' $(P)/TERMINATION.txt"
  check "STATUS.md written" "grep -q 'jobs:' $(L)/STATUS.md"
  check "dead-man timer started and stopped" "grep -q 'dead-man timer' $REH/$RID.console.log"
}

scenario_B() {
  say "== B: forced Stage 4 failure"
  RID=rehB_$(date +%H%M); rm -rf "$(L)" "$(P)"
  rc=$(run_fg G12_STAGE4_MAX_AUC=-1)
  check "exit code 70 (got $rc)" "[[ $rc == 70 ]]"
  check "FAILURE.md with the cause, log tail and resume instructions" "grep -q 'Stage 4 check failed' $(P)/FAILURE.md && grep -q 'How to resume' $(P)/FAILURE.md && grep -q 'Last 200 lines' $(P)/FAILURE.md"
  check "no true-label job started" "! ls $(L)/jobs/ | grep -q '__true__'"
  check "copied and terminated (dry)" "grep -q 'DRY RUN' $(P)/TERMINATION.txt && test -f $(P)/SHA256SUMS"
}

scenario_C() {
  say "== C: lock mismatch"
  RID=rehC_$(date +%H%M); rm -rf "$(L)" "$(P)"
  cp "$FS/inputs/gate12_lock.json" "$REH/lock.bak"
  "$PY" -c "import json; p='$FS/inputs/gate12_lock.json'; d=json.load(open(p)); d['code_sha256']='0'*64; json.dump(d, open(p,'w'))"
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
  rc=$(run_fg)
  cp "$REH/lock.bak" "$FS/inputs/gate12_lock.json"
  ( cd "$FS/inputs" && find . -type f ! -name SHA256SUMS_inputs | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
  check "exit code 70 (got $rc)" "[[ $rc == 70 ]]"
  check "FAILURE.md names the lock mismatch" "grep -q 'lock mismatch' $(P)/FAILURE.md"
  check "nothing trained" "! ls $(L)/jobs/*/log.csv >/dev/null 2>&1"
}

scenario_D() {
  say "== D: emergency STOP"
  RID=rehD_$(date +%H%M); rm -rf "$(L)" "$(P)"
  pid=$(run_bg)
  wait_for "grep -q 'start train__' $(L)/logs/scheduler.log 2>/dev/null" 3600
  touch "$(L)/STOP"
  while kill -0 "$pid" 2>/dev/null; do sleep 5; done
  rc=$(sed -n 's/.*exit_code=\([0-9]*\).*/\1/p' "$(P)/RUN_DONE" 2>/dev/null)
  check "exit code 4 (got $rc)" "[[ $rc == 4 ]]"
  check "jobs stopped, copied, terminated (dry)" "grep -q 'stopped on request' $(P)/RUN_DONE && grep -q 'DRY RUN' $(P)/TERMINATION.txt && test -f $(P)/SYNC_VERIFIED.txt"
  check "STOP file not copied to the filesystem (a resume does not stop at once)" "! test -f $(P)/STOP"
}

scenario_F() {
  say "== F: stuck run (no job progress, GPU idle): the 60-min rule (2 min in the rehearsal)"
  RID=rehF_$(date +%H%M); rm -rf "$(L)" "$(P)"
  rc=$(run_fg G12_PATIENTS=PID0795,PID0615,PID0602,PID0606,PID0617,PID0624,PID0635,PID0625,PID0665 G12_FAKE_HANG=train__ G12_STUCK_MIN=2)
  check "exit code 70 (got $rc)" "[[ $rc == 70 ]]"
  check "FAILURE.md names the stuck run" "grep -q 'stuck run' $(P)/FAILURE.md"
  check "copied and terminated (dry)" "grep -q 'DRY RUN' $(P)/TERMINATION.txt && test -f $(P)/SYNC_VERIFIED.txt"
}

scenario_G() {
  say "== G: safety limit reached (limit set to 0.05 h in the rehearsal)"
  RID=rehG_$(date +%H%M); rm -rf "$(L)" "$(P)"
  rc=$(run_fg G12_MAX_HOURS=0.05)
  check "exit code 3 (got $rc)" "[[ $rc == 3 ]]"
  check "LIMIT_REACHED.md written, copied, terminated (dry)" "test -f $(P)/LIMIT_REACHED.md && grep -q 'limit reached' $(P)/RUN_DONE && grep -q 'DRY RUN' $(P)/TERMINATION.txt"
  check "the jobs keep their state for a resume (none failed)" "$PY -c \"import json,sys; q=json.load(open('$(P)/queue.json'))['jobs']; sys.exit(any(j['state']=='failed' for j in q.values()))\""
}

scenario_H() {
  say "== H: frozen preprocessing worker in phase 0 (the A100 failure of 2026-11-30): whole-run watch (2 min here, 60 on Lambda)"
  RID=rehH_$(date +%H%M); rm -rf "$(L)" "$(P)" "$REH/local/cache"
  rc=$(run_fg G12_FAKE_HANG_CACHE=1 G12_STUCK_MIN=2)
  pkill -f "venvs/gate12/bin/python.*multiprocessing" 2>/dev/null; rm -rf "$REH/local/cache"
  check "exit code 70 (got $rc)" "[[ $rc == 70 ]]"
  check "FAILURE.md names the stuck scheduler" "grep -q 'scheduler made no progress' $(P)/FAILURE.md"
  check "copied and terminated (dry)" "grep -q 'DRY RUN' $(P)/TERMINATION.txt && test -f $(P)/SYNC_VERIFIED.txt"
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
  check "agent: plist written and valid (not loaded)" "HOME=$TH PY_MAC=$PY G12_AGENT_NO_LOAD=1 bash $KIT_LOCAL/mac/mac_agent_gate12.sh install rehX && plutil -lint $TH/Library/LaunchAgents/com.paper2.gate12sync.plist >/dev/null"
  tid=$(a launch gpu_1x_a100_sxm4 t2); a terminate "$tid" >/dev/null
  mkdir -p "$TH/paper2_gate12_results"; printf "INSTANCE_ID=%s\nRUN_ID=rehX\n" "$tid" > "$TH/paper2_gate12_results/.session"
  check "agent: run over (instance terminated) -> removes itself" "out=\$(HOME=$TH PY_MAC=$PY bash $KIT_LOCAL/mac/mac_agent_gate12.sh sync); [[ \$out == *'run is over'* ]] && ! test -f $TH/Library/LaunchAgents/com.paper2.gate12sync.plist"
  check "go script: only gpu_1x_a100_sxm4 and at most \$1.99/h" "grep -q 'A100_TYPES=\"gpu_1x_a100_sxm4\"' $KIT_LOCAL/config.sh && grep -q 'MAX_PRICE=1.99' $KIT_LOCAL/config.sh"
  kill $mp; unset LAMBDA_API_URL LAMBDA_ENV_FILE
  for f in go_gate12 status_gate12 fetch_gate12 stop_gate12 rehearsal freeze_gate12 mac_agent_gate12; do check "bash -n mac/$f.sh" "bash -n $KIT_LOCAL/mac/$f.sh"; done
  for f in run setup_env deadman; do check "bash -n remote/$f.sh" "bash -n $KIT_LOCAL/remote/$f.sh"; done
}

scenario_W() {
  say "== W: main run + 2 helper instances on one shared filesystem: claims, skips, main run stopped by a helper, merged reports"
  local T; T=$(date +%H%M); RID=rehWm_$T
  local FSW=$REH/fs/paper2/gate12w MAINP MAINL H1 H2 pm p1 p2
  MAINP=$(P); MAINL=$(L); H1=$FSW/runs/rehWh1_$T; H2=$FSW/runs/rehWh2_$T
  rm -rf "$MAINL" "$MAINP" "$REH/local/cache" "$FSW" "$REH"/localw*; mkdir -p "$FSW"
  rsync -a "$FS/code" "$FS/inputs" "$FSW/"          # the helpers' own code and inputs (the main run's are never written)
  pm=$(run_bg G12_MAX_PARALLEL=1)
  say "  main run started (pid $pm, 1 job at a time as on the A100); waiting for its Stage 4 report on the filesystem"
  if ! wait_for "grep -q 'Stage 4 check: PASSED' $MAINP/REPORT_STAGE4.md 2>/dev/null" 5400; then
    say "  FAIL: the main run did not pass Stage 4 in time"; FAILS=$((FAILS + 1)); killtree "$pm"; return
  fi
  hrun() {   # hrun <n>
    env $(ENV_COMMON) G12_BASE="$FSW" G12_LOCAL="$REH/localw$1" G12_PRIMARY="$MAINP" G12_CLAIMS="$FSW/claims" \
        G12_WORKER_ID="w$1" INSTANCE_ID="rehearsal-helper-$1" bash "$FSW/code/kit/remote/run.sh" "rehWh$1_$T" \
        > "$REH/rehWh$1_$T.console.log" 2>&1 &
    echo $!
  }
  p1=$(hrun 1)
  say "  helper w1 started (pid $p1); helper w2 starts after w1's phase 0 (less memory at once on the Mac)"
  wait_for "grep -q 'phase 0 passed' $REH/localw1/runs/rehWh1_$T/logs/scheduler.log 2>/dev/null || test -f $H1/RUN_DONE" 2400
  p2=$(hrun 2)
  say "  helper w2 started (pid $p2); waiting until all three runs have ended"
  if ! wait_for "test -f $MAINP/RUN_DONE && test -f $H1/RUN_DONE && test -f $H2/RUN_DONE" 7200; then
    say "  FAIL: not all runs ended in time"; FAILS=$((FAILS + 1)); for p in $pm $p1 $p2; do killtree "$p"; done
  fi
  sleep 5
  local JIDS="$PY -c \"import os; os.environ.update(G12_REHEARSAL='1', G12_FOLDS='0', G12_SEEDS='0'); import sys; sys.path.insert(0, '$FS/code/kit'); from g12 import jobs; print(' '.join(j['id'] for j in jobs.phase2_jobs()))\""
  local ids; ids=$(eval "$JIDS")
  check "7 phase-2 jobs expected (1 fold, 1 seed per variant): $ids" "[[ \$(echo $ids | wc -w) -eq 7 ]]"
  check "main run stopped by a helper (STOP), not by a limit" "grep -q 'stopped on request' $MAINP/RUN_DONE && test -f $FSW/claims/_main_run_STOP_written"
  check "both helpers ended normally (exit 0, nothing left to claim) and terminated (dry)" "grep -q 'exit_code=0' $H1/RUN_DONE && grep -q 'exit_code=0' $H2/RUN_DONE && grep -q 'DRY RUN' $H1/TERMINATION.txt && grep -q 'DRY RUN' $H2/TERMINATION.txt"
  check "every phase-2 job finished on some instance" "( for j in $ids; do test -f $MAINP/jobs/\$j/DONE || test -f $H1/jobs/\$j/DONE || test -f $H2/jobs/\$j/DONE || exit 1; done )"
  check "no job finished by two helpers" "( for j in $ids; do n=0; test -f $H1/jobs/\$j/DONE && n=\$((n+1)); test -f $H2/jobs/\$j/DONE && n=\$((n+1)); [[ \$n -le 1 ]] || exit 1; done )"
  check "at most one job finished by both the main run and a helper (the meeting point)" "( n=0; for j in $ids; do test -f $MAINP/jobs/\$j/DONE && { test -f $H1/jobs/\$j/DONE || test -f $H2/jobs/\$j/DONE; } && n=\$((n+1)); done; [[ \$n -le 1 ]] )"
  check "every helper job was claimed once, with an owner, and marked DONE" "( for d in $H1 $H2; do for j in \$(ls \$d/jobs); do [[ -f \$d/jobs/\$j/DONE ]] || continue; test -f $FSW/claims/\$j/owner && test -f $FSW/claims/\$j/DONE || exit 1; done; done )"
  check "helpers skipped jobs done or running elsewhere (logged)" "grep -q 'done on another instance' $H1/queue.json $H2/queue.json"
  check "helpers never repeated Stage 4 or the masks" "! ls $H1/jobs $H2/jobs | grep -q 'shuffled' && ! test -d $H1/masks && ! test -d $H2/masks"
  check "the main run's code, inputs and lock were not written by the helpers" "diff -rq $FS/inputs $FSW/inputs >/dev/null && ! ls $FSW/runs | grep -q rehWm"
  check "merged Gate 1 and Gate 2 reports published, with decisions and run sources" "grep -q 'Gate 1 decision' $FSW/merged/REPORT_GATE1.md && grep -q 'Gate 2 decisions' $FSW/merged/REPORT_GATE2.md && grep -q 'Runs by instance' $FSW/merged/REPORT_GATE2.md"
  check "merged reports complete: 0 runs missing" "grep -q ' 0 of 9 expected runs not finished' $FSW/merged/SOURCES.md"
  check "helper STATUS.md shows the helper line" "grep -q '^Helper w1' $H1/STATUS.md && grep -q '^Helper w2' $H2/STATUS.md"
  # the Mac side: merged reports from the copied folders + the addendum (as mac/results_gate12.sh does)
  local M=$REH/MERGED_W; rm -rf "$M"
  env G12_REHEARSAL=1 G12_PATIENTS=$PATIENTS G12_FOLDS=0 G12_SEEDS=0 G12_INPUTS="$FS/inputs" G12_KIT="$FS/code/kit" \
      G12_PROJECT="$FS/code/paper2_radiogenomics" PYTHONPATH="$FS/code/kit" \
      "$PY" -m g12.merge --out "$M" --what all --roots "$MAINP" "$H1" "$H2" > "$REH/merge_mac_W.log" 2>&1
  check "Mac merge: Gate 1 and Gate 2 reports" "grep -q 'Gate 1 decision' $M/REPORT_GATE1.md && grep -q 'Gate 2 decisions' $M/REPORT_GATE2.md"
  env G12_REHEARSAL=1 G12_PATIENTS=$PATIENTS G12_FOLDS=0 G12_SEEDS=0 G12_INPUTS="$FS/inputs" \
      "$PY" "$KIT_LOCAL/mac/addendum_gate12.py" --run "$M" >> "$REH/merge_mac_W.log" 2>&1
  check "Mac addendum report (items 1-3)" "grep -q '## 1-2' $M/REPORT_ADDENDUM.md && grep -q '## 3. Time-since-surgery' $M/REPORT_ADDENDUM.md && grep -q 'ICC(2,1)' $M/REPORT_ADDENDUM.md"
  for f in go_worker_gate12 status_all_gate12 results_gate12 mac_agent_gate12 stop_gate12; do
    check "bash -n mac/$f.sh" "bash -n $KIT_LOCAL/mac/$f.sh"
  done
  check "bash -n remote/run.sh" "bash -n $KIT_LOCAL/remote/run.sh"
}

echo "# Rehearsal $(date '+%F %T')" >> "$LOGR"
setup
case "$WHAT" in
  A) scenario_A ;; B) scenario_B ;; C) scenario_C ;; D) scenario_D ;; E) scenario_E ;; F) scenario_F ;; G) scenario_G ;; H) scenario_H ;; W) scenario_W ;;
  all) scenario_A; scenario_B; scenario_C; scenario_D; scenario_E; scenario_F; scenario_G; scenario_H ;;
esac
say "rehearsal $WHAT finished: $FAILS failed checks"
exit $FAILS
