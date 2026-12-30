#!/usr/bin/env bash
# UCSF-ALPTDG files needed for Gate 0 (and for every later step), extracted from the original zip: per scan
# t1, t1ce, t2, flair, seg (2980 files, 15.7 GB unpacked) + the clinical workbook. Not extracted: the subtraction
# images and change maps (14.5 GB). Run on the machine that holds the zip (the Mac or the laptop); the output folder
# must be on an encrypted disk (data use agreement). Safe to re-run (existing files are skipped).
#   bash laptop/make_alptdg_subset.sh <UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip> <data folder>/UCSF-ALPTDG
set -euo pipefail
Z="${1:?zip}"; OUT="${2:?output folder, e.g. ~/paper2_data/UCSF-ALPTDG}"
mkdir -p "$OUT"
unzip -n -q "$Z" "*UNBLINDED_FINAL.xlsx" "*_time[12]_t1.nii.gz" "*_time[12]_t1ce.nii.gz" "*_time[12]_t2.nii.gz" \
  "*_time[12]_flair.nii.gz" "*_time[12]_seg.nii.gz" -d "$OUT"
n=$(find "$OUT" -name "*_time[12]_*.nii.gz" | wc -l | tr -d ' ')
p=$(find "$OUT" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')
echo "$OUT: $p patient folders, $n image/mask files (expected 298 and 2980), $(du -sh "$OUT" | cut -f1)"
[[ "$n" == 2980 && "$p" == 298 ]] || { echo "COUNTS DIFFER: check the zip (unzip -t) and re-run"; exit 1; }
