# Settings of the L2S kit: the 3 superseded amendment input files on amel-filesystem (paper2/amend/inputs) replaced by
# the frozen 7 December versions (fix approved by the investigator, 11 Dec 2026, after the A0 stop of L2 run
# final_20261211_1928). Sourced by the mac/ scripts; contacts nothing by itself.
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAC_RESULTS=~/paper2_final_results/L2S              # run folders copied back from amel-filesystem, session file
SESSION_FILE=${SESSION_FILE:-$MAC_RESULTS/.session} # INSTANCE_ID, IP, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"
REMOTE_KIT=amel-filesystem/paper2/final/L1/amend_sync/kit     # under ~ on the instance (final/L1: known area of the A0 check)
REMOTE_RUNS=amel-filesystem/paper2/final/L1/amend_sync/runs   # logs, BEFORE/AFTER records, report (persistent)
REMOTE_AMEND=amel-filesystem/paper2/amend/inputs              # the folder brought in line with the Mac
AMEND_BUNDLE=~/paper2_amend_bundle                            # frozen 7 December versions (inputs/) and the 4 December backups
FINAL_INPUTS=~/paper2_final_bundle/inputs                     # frozen_hashes.json (lock 507f14b8, amendment code 085f2845)
PROJECT_LOCAL=~/paper2_radiogenomics                          # lambda_amend, src, configs, models/nnunet_v1 (copied into the kit)
MAX_PRICE=1.99                                                # $/h; launch refused above this
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}               # PyYAML for g12.lock on the Mac; Lambda API client
API_PY="$KIT_LOCAL/mac/lambda_api.py"
mkdir -p "$MAC_RESULTS"
