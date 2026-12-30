# Shared settings of the Paper 2 Mac scripts (sourced, not run). The instance itself is launched and terminated with
# Paper 1's kit (~/paper_cmig/run_kit/lambda_session), which saves the instance IP in its .session file.
P1_KIT=~/paper_cmig/run_kit/lambda_session
SESSION_FILE=$P1_KIT/.session
SSH_KEY=~/.ssh/lambda_nopass
SSH_OPTS="-i $SSH_KEY -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new"
SSH="ssh $SSH_OPTS"
LOCAL=~/paper2_radiogenomics
REMOTE=amel-filesystem/paper2/paper2_radiogenomics   # on the instance, under ~ (persistent filesystem)
REMOTE_DATA=amel-filesystem/paper2/data              # = data_root in configs/paths.yaml
[ -f "$SESSION_FILE" ] && source "$SESSION_FILE"
: "${IP:?no instance IP: launch one with $P1_KIT/step2_launch.sh first}"
