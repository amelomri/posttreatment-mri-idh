# Settings of the Gate 1/2 kit (sourced by the mac/ scripts; contacts nothing by itself).
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_LOCAL="$(cd "$KIT_LOCAL/.." && pwd)"
BUNDLE=~/paper2_stage6_bundle                        # inputs/ (development tables, frozen pre-registration, lock)
MAC_RESULTS=~/paper2_stage6_results                  # results fetched from amel-filesystem, session file
SESSION_FILE=${SESSION_FILE:-$MAC_RESULTS/.session} # INSTANCE_ID, IP, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE (helpers: .session_w<N>)
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"   # one reused SSH connection (2026-12-02: new connections were blocked after ~15 in a minute)
REMOTE_BASE=${REMOTE_BASE:-amel-filesystem/paper2/stage6}   # under ~ on the instance (helpers: .../stage6w)
MAIN_BASE=amel-filesystem/paper2/stage6              # the main run's code, inputs and runs (never written by helpers)
HELPER_BASE=amel-filesystem/paper2/stage6w           # helpers: own code, inputs, runs, claims/, merged/
REMOTE_DATA=amel-filesystem/paper2/gate0/data        # ALPTDG images uploaded for Gate 0 (verified by SHA-256)
A100_TYPES="gpu_1x_a100_sxm4"                       # the only type allowed (instruction of 2026-11-30)
MAX_PRICE=1.99                                       # $/h; launch refused above this
AGENT_LABEL=${AGENT_LABEL:-com.paper2.stage6sync}    # launchd job copying results to the Mac every 30 min (helpers: .w<N>)
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}
API_PY="$KIT_LOCAL/mac/lambda_api.py"
mkdir -p "$MAC_RESULTS"
