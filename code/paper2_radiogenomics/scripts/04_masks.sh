#!/usr/bin/env bash
# Step 4: automatic masks M1 (5-fold ensemble) and M2 (each fold) with the nnU-Net fold models (GPU).
# First time the inference on 5 scans, then run everything (it skips scans that are done).
source "$(dirname "$0")/common.sh"
$PY -m radiogenomics.nnunet_masks --limit 5
# $PY -m radiogenomics.nnunet_masks                # all scans (resumable)
