#!/bin/bash
# Run on your MAC, only during a Lambda session the owner has approved. Uploads the laptop's Gate 0 results (the
# export of laptop/run_gate0.sh STAGE=export, unpacked on the Mac) into work/ on the Lambda filesystem, so that the
# nnU-Net masks, Gates 1-2 and everything after use the SAME frozen split (splits.json, patients.csv, manifest with
# paths relative to data_root). Never overwrites a file that already exists on Lambda (--ignore-existing).
#   tar -xzf paper2_gate0_<date>.tar.gz -C ~/paper2_gate0      (gives ~/paper2_gate0/work)
#   bash lambda/upload_work.sh ~/paper2_gate0/work
source "$(dirname "$0")/config.sh"
SRC="${1:?unpacked laptop work folder}"
[[ -f "$SRC/splits.json" && -f "$SRC/manifest.csv" ]] || { echo "$SRC: no splits.json / manifest.csv"; exit 1; }
rsync -a --ignore-existing --itemize-changes -e "$SSH" --exclude 'cache/*.npz' --exclude 'brats_matches.csv' \
  "$SRC/" ubuntu@$IP:~/$REMOTE/work/
echo "uploaded to ~/$REMOTE/work. On Lambda: step 4 (masks), then step 5 re-matches BraTS with the reference masks and"
echo "builds the full cache (the expert-only laptop cache is not uploaded)."
