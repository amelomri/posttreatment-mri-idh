# Settings of the checkpoint backup kit (prepared 12 Dec 2026 at the investigator's request, after Lambda stopped
# offering gpu_1x_a100_sxm4 and us-east-1 had no capacity): the 81 checkpoints of the final evaluation are copied from
# amel-filesystem to this Mac and checked against their frozen SHA-256. Sourced by the mac/ scripts; contacts nothing.
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP=~/paper2_checkpoint_backup                    # files/<path under amel-filesystem> (verified copies, read-only)
RUNS_LOCAL=$BACKUP/runs                              # one folder per launch: records, report
SESSION_FILE=${SESSION_FILE:-$BACKUP/.session}       # INSTANCE_ID, RUN_ID, LAUNCH_EPOCH, PRICE, ITYPE, IP
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=30 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$BACKUP/known_hosts -o ControlMaster=auto -o ControlPath=$BACKUP/.cm_%C -o ControlPersist=15m"
REMOTE_FS=amel-filesystem                            # under ~ on the instance; ONLY READ (nothing is written there)
REMOTE_WORK=bk                                       # ~/bk on the instance's own disk: manifest, guard, records
MAX_PRICE=${MAX_PRICE:-10}                           # $/h; launch refused above this (override: MAX_PRICE=... bash go_backup.sh)
MIN_FREE_GB=6                                        # free space the Mac must have before a launch
PY_MAC=${PY_MAC:-$HOME/venvs/gate12/bin/python}      # Lambda API client (standard library), manifest check
API_PY="$KIT_LOCAL/mac/lambda_api.py"
mkdir -p "$BACKUP" "$RUNS_LOCAL"
