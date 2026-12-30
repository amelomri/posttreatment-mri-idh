#!/usr/bin/env bash
# READ-ONLY diagnosis of the running instance (changes nothing, starts nothing, stops nothing).
#   bash ~/paper2_radiogenomics/lambda_gate12/mac/diag_gate12.sh
source "$(dirname "$0")/../config.sh"
source "$SESSION_FILE"
ssh $SSH_OPTS "ubuntu@$IP" "
echo '--- uptime / memory'; uptime; free -g | head -2
echo '--- cache files'; echo tensors: \$(ls ~/g12/cache/tensors 2>/dev/null | wc -l)  npz: \$(ls ~/g12/cache/npz 2>/dev/null | wc -l)
echo '--- python processes (highest CPU first)'
ps -eo pid,ppid,etime,pcpu,stat,args --sort=-pcpu | grep '[p]ython' | cut -c1-150 | head -15
echo '--- number of python processes'; ps -eo args | grep -c '[p]ython'
echo '--- last log lines'; tail -5 ~/g12/runs/$RUN_ID/logs/scheduler.log
"
