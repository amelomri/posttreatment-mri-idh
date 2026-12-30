# Settings of the L1R kit: lossless re-orientation of the UCSD-PTGBM inputs to LPS voxel order, on Lambda
# (option 1 approved by the investigator, 11 Dec 2026). Sourced by the mac/ scripts; contacts nothing by itself.
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAC_RESULTS=~/paper2_final_results/L1R              # run folders copied back from amel-filesystem, session file
SESSION_FILE=${SESSION_FILE:-$MAC_RESULTS/.session} # INSTANCE_ID, IP, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"
REMOTE_KIT=amel-filesystem/paper2/final/L1/reorient/kit     # under ~ on the instance (final/L1: known area of the A0 check)
REMOTE_RUNS=amel-filesystem/paper2/final/L1/reorient/runs   # logs, record, report (persistent)
REMOTE_DATA=amel-filesystem/paper2/final/ucsd_ptgbm         # originals (read-only) and the copies in lps/
MAX_PRICE=1.99                                              # $/h; launch refused above this
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}             # Lambda API client (standard library only)
API_PY="$KIT_LOCAL/mac/lambda_api.py"
mkdir -p "$MAC_RESULTS"
