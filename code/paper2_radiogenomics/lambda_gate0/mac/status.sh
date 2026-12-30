#!/usr/bin/env bash
# Mac, any time while YOUR instance runs. READ-ONLY: shows the stage, timings and the end of the log. Copies nothing,
# stops nothing, never launches anything.
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/status.sh
source "$(dirname "$0")/../config.sh"
source "$SESSION_FILE" 2>/dev/null; : "${IP:?no session file}"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN" 2>/dev/null); : "${RUN_ID:?no run started yet}"
R="$REMOTE_BASE/runs/$RUN_ID"
ssh $SSH_OPTS ubuntu@$IP "echo \"instance time \$(date '+%F %T') | run $RUN_ID\"; \
  echo '--- stages:'; cat ~/$R/outputs/timings.tsv 2>/dev/null; ls ~/$R/state 2>/dev/null | tr '\n' ' '; echo; \
  echo '--- PDGM download:'; tail -2 ~/$R/outputs/logs/pdgm_download.log 2>/dev/null; \
  echo '--- pipeline log:'; tail -8 ~/$R/outputs/logs/pipeline.log; \
  echo '--- finished?'; cat ~/$R/outputs/RUN_DONE 2>/dev/null || echo 'not yet'" \
  || echo "instance not reachable"
echo "--- on the Mac: $(find "$MAC_RESULTS/$RUN_ID/outputs" -type f 2>/dev/null | wc -l | tr -d ' ') files in $MAC_RESULTS/$RUN_ID"
