# Settings of the Gate 0 preparation kit (sourced by the mac/ scripts, not run). Nothing here contacts Lambda.
KIT_LOCAL="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_LOCAL="$(cd "$KIT_LOCAL/.." && pwd)"                     # ~/paper2_radiogenomics
P1_KIT=~/paper_cmig/run_kit/lambda_session                       # your launch kit (you launch the instance yourself)
SESSION_FILE=$P1_KIT/.session                                    # IP and INSTANCE_ID, written by its step2_launch.sh
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=6 -o StrictHostKeyChecking=accept-new"
API=https://cloud.lambdalabs.com/api/v1

ZIP=~/Downloads/UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip       # ALPTDG original (only read)
DATACHECK=~/paper2_datacheck                                    # data verification of 2026-11-27
APPB=$DATACHECK/out/appendixB_2026-11-27
PROTOCOL=~/Downloads/Paper2_study_protocol_v6.pdf
BUNDLE=~/paper2_gate0_bundle                                    # upload staging on the Mac (FileVault disk)
MAC_RESULTS=~/paper2_gate0_lambda                               # results copied back here
REMOTE_BASE=amel-filesystem/paper2/gate0                        # on the instance, under ~
SPLIT_SHA=ea1bb1dc2e86b33fe680809e56d30631a4d701f310d431232b26f522a3bcd03e   # frozen split v1

MAX_HOURS=${MAX_HOURS:-16}      # watcher and instance dead-man timer: terminate after this many hours in any case
GRACE_MIN=${GRACE_MIN:-120}     # instance safety net: terminates itself this long after RUN_DONE if the Mac did not
