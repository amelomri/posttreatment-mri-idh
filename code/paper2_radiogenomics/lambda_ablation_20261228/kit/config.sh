# Settings of the ablation kit (sourced by the mac/ scripts; contacts nothing by itself).
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_LOCAL="$(cd "$KIT_LOCAL/.." && pwd)"                # the dated project copy (src, configs, models)
BUNDLE=${BUNDLE:-~/paper2_ablation_bundle}                   # inputs/ (development tables, frozen amendment, lock)
MAC_RESULTS=~/paper2_ablation_results                        # results copied back from amel-filesystem, session files
CAMPAIGN=${CAMPAIGN:-abl_20261228}                           # all instances of one campaign share its claims folder
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$MAC_RESULTS/known_hosts -o ControlMaster=auto -o ControlPath=$MAC_RESULTS/.cm_%C -o ControlPersist=15m"
CAMP_BASE=amel-filesystem/paper2/ablation/$CAMPAIGN         # under ~ on the instance: claims/ + one folder per instance
REMOTE_DATA=amel-filesystem/paper2/gate0/data                # ALPTDG development images (verified by SHA-256)
STAGE4_RUN=amel-filesystem/paper2/gate12/runs/gate12_20261130_1451   # out-of-fold Stage 4 masks (pass c)
INDEP_RUN=amel-filesystem/paper2/amend/nnunet_runs/nnunet_20261204_2303   # independent nnU-Net masks (pass d)
A100_TYPES="gpu_1x_a100_sxm4"                                # the only type allowed (as every earlier deep-model run)
MAX_PRICE=1.99                                               # $/h; launch refused above this
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}
API_PY="$KIT_LOCAL/mac/lambda_api.py"
mkdir -p "$MAC_RESULTS"
tag_of() {   # tag_of A1,A3 -> A1A3 (one session file per instance)
  echo "$1" | tr -d ' ,' | tr '[:lower:]' '[:upper:]'
}
