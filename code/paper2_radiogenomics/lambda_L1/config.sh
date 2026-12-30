# Settings of the L1 kit: UCSD-PTGBM download (images and segmentations only) + format check, on Lambda.
# Sourced by the mac/ scripts; contacts nothing by itself.
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAC_RESULTS=~/paper2_final_results/L1               # run folders copied back from amel-filesystem, session file
SESSION_FILE=${SESSION_FILE:-$MAC_RESULTS/.session} # INSTANCE_ID, IP, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"
REMOTE_KIT=amel-filesystem/paper2/final/L1/kit      # under ~ on the instance
REMOTE_RUNS=amel-filesystem/paper2/final/L1/runs    # logs, listings, manifests, report (persistent)
REMOTE_DATA=amel-filesystem/paper2/final/ucsd_ptgbm # the two packages (persistent; read by Phase A)
MAX_PRICE=1.99                                      # $/h; launch refused above this
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}     # Lambda API client (standard library only)
PY_IDS=${PY_IDS:-$HOME/venvs/gate0/bin/python}      # Mac ID check (openpyxl; ID columns only)
API_PY="$KIT_LOCAL/mac/lambda_api.py"
ASCLI_TGZ=aspera-cli-4.30.0-linux-x86_64-glibc2.28-portable.tgz
ASCLI_SHA=982de0eb74adde52b71d2f8a0e3f43d1105eabd64f3be6e818b994f0d6c91bc8   # = GitHub release digest (IBM/aspera-cli v4.30.0)
mkdir -p "$MAC_RESULTS"
