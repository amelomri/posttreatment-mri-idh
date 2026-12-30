#!/bin/bash
# Run on your MAC after launching the instance. Copies the project code to the Lambda filesystem: new and changed
# files only. Never deletes anything on Lambda, and never overwrites a file that is newer there (--update), e.g. a
# config you edited on Lambda. Not uploaded: work/ (it lives on Lambda), manuscript/, the checkpoints
# (00_setup_env.sh copies them on Lambda from Paper 1's verified copies).
source "$(dirname "$0")/config.sh"
$SSH ubuntu@$IP "mkdir -p ~/$REMOTE ~/$REMOTE_DATA"
rsync -a --update --itemize-changes -e "$SSH" \
  --exclude 'work/' --exclude 'manuscript/' --exclude '__pycache__/' --exclude '.DS_Store' \
  --exclude 'models/nnunet_v1/fold_*' \
  "$LOCAL/" ubuntu@$IP:~/$REMOTE/
echo "uploaded to ~/$REMOTE on $IP"
