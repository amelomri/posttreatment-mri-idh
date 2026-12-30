# Settings of the final-evaluation L2 kit (Phase A, blind; sourced by the mac/ scripts; contacts nothing by itself).
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_LOCAL="$(cd "$KIT_LOCAL/.." && pwd)"
BUNDLE=~/paper2_final_bundle                        # inputs/ (label-free; final_lock.json written at the code freeze)
AMEND_BUNDLE=~/paper2_amend_bundle                  # frozen amendment inputs (lock 507f14b8, verified before launch)
MAC_RESULTS=~/paper2_final_results/L2               # session files, copies of amel-filesystem
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"
REMOTE_B=amel-filesystem/paper2/final/L2            # under ~ on every instance: code/, inputs/, shared_<run>/, runs/
ITYPE=gpu_1x_a100_sxm4                              # the ONLY type of every L2 instance; never substituted
MAX_PRICE=1.99                                      # $/h; launch refused above this
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}     # Lambda API client (standard library), lock checks
PY_G0=${PY_G0:-$HOME/venvs/gate0/bin/python}        # Phase B, A4 record
API_PY="$KIT_LOCAL/mac/lambda_api.py"
WORKERS=(main w1 w2)                                # main instance + 2 helpers
session_file() { echo "$MAC_RESULTS/.session_$1"; } # INSTANCE_ID, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE, IP
mkdir -p "$MAC_RESULTS"
