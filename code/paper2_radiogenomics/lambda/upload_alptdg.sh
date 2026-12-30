#!/bin/bash
# Run on your MAC, with an instance running (lambda/README.md part C):
#   bash ~/paper2_radiogenomics/lambda/upload_alptdg.sh ~/Downloads/UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip
# Copies the zip (or a folder) to <data_root>/downloads/UCSF-ALPTDG on Lambda; the Mac copy is only read. Resumes if
# interrupted (run it again). For a zip: compares the md5 on both sides, then unpacks it into <data_root>/UCSF-ALPTDG
# (298 patient folders + the clinical workbook, the layout configs/cohorts.yaml expects). Keep the Mac copy until
# this prints "md5 OK".
source "$(dirname "$0")/config.sh"
SRC="${1:?give the ALPTDG zip (or the local folder of the download)}"
DL="$REMOTE_DATA/downloads/UCSF-ALPTDG"
$SSH ubuntu@$IP "mkdir -p ~/$DL ~/$REMOTE_DATA/UCSF-ALPTDG"
if [ -d "$SRC" ]; then
  du -sh "$SRC"
  rsync -a --partial --progress -e "$SSH" "$SRC/" ubuntu@$IP:~/$DL/
  $SSH ubuntu@$IP "du -sh ~/$DL; ls ~/$DL | head"
  exit 0
fi
[ -f "$SRC" ] || { echo "not a file or folder: $SRC"; exit 1; }
NAME=$(basename "$SRC")
ls -lh "$SRC"
echo "md5 on the Mac (about 1-2 min) ..."
LOCAL_MD5=$(md5 -q "$SRC")
rsync -a --partial --append-verify --progress -e "$SSH" "$SRC" ubuntu@$IP:~/$DL/
REMOTE_MD5=$($SSH ubuntu@$IP "md5sum ~/$DL/'$NAME' | cut -d' ' -f1")
if [ "$LOCAL_MD5" != "$REMOTE_MD5" ]; then
  echo "md5 DIFFERENT (Mac $LOCAL_MD5, Lambda $REMOTE_MD5): delete the Lambda copy and run this again"; exit 1
fi
echo "md5 OK ($LOCAL_MD5)"
$SSH ubuntu@$IP "command -v unzip >/dev/null || sudo apt-get install -y -qq unzip; cd ~/$REMOTE_DATA/UCSF-ALPTDG && unzip -q -n ~/$DL/'$NAME' && \
  echo \"patient folders: \$(ls -d [0-9]*/ | wc -l) (expect 298); files: \$(find . -name '*.nii.gz' | wc -l) (expect 4768)\"; ls *.xlsx"
