#!/bin/bash
# Run on your MAC before terminating the instance. Copies the small outputs of work/ (manifest, splits, features,
# tables, predictions, training logs) into ~/paper2_radiogenomics/work_lambda/ (a new folder). Nothing on Lambda
# changes. Not copied (large, stay on the filesystem): cache/, masks/, nnunet_inputs/, model weights (*.pt).
source "$(dirname "$0")/config.sh"
mkdir -p "$LOCAL/work_lambda"
rsync -a -m -e "$SSH" \
  --exclude 'cache/*.npz' --exclude 'masks/' --exclude 'nnunet_inputs/' --exclude '*.pt' \
  ubuntu@$IP:~/$REMOTE/work/ "$LOCAL/work_lambda/"
du -sh "$LOCAL/work_lambda"
