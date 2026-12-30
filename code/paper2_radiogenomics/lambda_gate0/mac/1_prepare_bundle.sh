#!/usr/bin/env bash
# STEP 1 (Mac only; does NOT contact Lambda, costs nothing). Run it before launching the instance.
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/1_prepare_bundle.sh
# Builds ~/paper2_gate0_bundle (FileVault disk):
#   data/UCSF-ALPTDG/   T1, T1c, T2, FLAIR and the expert segmentation of all 596 examinations (both time points)
#                       + the clinical workbook, extracted from the original zip (subtraction images not extracted)
#   inputs/             frozen split (+ SHA-256), label / provenance tables, BraTS matching, Appendix B outputs,
#                       PREREGISTRATION.md, protocol v6, the data-verification scripts (~/paper2_datacheck)
#   SHA256SUMS_data, SHA256SUMS_inputs   checked again on Lambda after the upload
# Safe to re-run: files already extracted are skipped; inputs and checksums are refreshed.
set -euo pipefail
source "$(dirname "$0")/../config.sh"

fdesetup status | grep -q "FileVault is On" || { echo "FileVault is off: the ALPTDG data use agreement needs an encrypted disk"; exit 1; }
[[ -f "$ZIP" ]] || { echo "missing $ZIP"; exit 1; }
mkdir -p "$BUNDLE/data" "$BUNDLE/inputs"

echo "== 1. ALPTDG subset from the zip (about 15.7 GB; a few minutes)"
bash "$PROJECT_LOCAL/laptop/make_alptdg_subset.sh" "$ZIP" "$BUNDLE/data/UCSF-ALPTDG"

echo "== 2. inputs"
I="$BUNDLE/inputs"
rm -rf "$I"; mkdir -p "$I/datacheck/frozen" "$I/datacheck_scripts"
rsync -a "$APPB/frozen/work" "$APPB/frozen/configs" "$I/datacheck/frozen/"
rsync -a --exclude 'frozen' --exclude 'coarse_overlap.npy' "$APPB/" "$I/datacheck/"
rsync -a --exclude '__pycache__' "$DATACHECK/appendix_b/" "$I/datacheck_scripts/"
cp "$DATACHECK/brats_pool_match.py" "$I/datacheck_scripts/" 2>/dev/null || true
cp "$PROJECT_LOCAL/PREREGISTRATION.md" "$I/"
cp "$PROTOCOL" "$I/" || { echo "missing protocol: $PROTOCOL"; exit 1; }
cp "$PROJECT_LOCAL/models/nnunet_v1/splits_final.json" "$I/nnunet_splits_final.json"
got=$(shasum -a 256 "$I/datacheck/frozen/work/splits.json" | cut -d' ' -f1)
[[ "$got" == "$SPLIT_SHA" ]] || { echo "frozen split SHA-256 differs ($got): stop"; exit 1; }
echo "   frozen split SHA-256 OK ($got)"

echo "== 3. checksums (SHA-256 of every file; about 2 min)"
( cd "$BUNDLE" && find data -type f ! -name '.DS_Store' -print0 | sort -z | xargs -0 shasum -a 256 > SHA256SUMS_data )
( cd "$BUNDLE" && find inputs -type f ! -name '.DS_Store' -print0 | sort -z | xargs -0 shasum -a 256 > SHA256SUMS_inputs )
echo
echo "bundle ready: $BUNDLE"
echo "   ALPTDG: $(find "$BUNDLE/data/UCSF-ALPTDG" -name '*.nii.gz' | wc -l | tr -d ' ') files (expected 2980), $(du -sh "$BUNDLE/data" | cut -f1)"
echo "   inputs: $(find "$I" -type f | wc -l | tr -d ' ') files, $(du -sh "$I" | cut -f1)"
echo "   checksums: $(wc -l < "$BUNDLE/SHA256SUMS_data" | tr -d ' ') data + $(wc -l < "$BUNDLE/SHA256SUMS_inputs" | tr -d ' ') inputs"
echo "Next (only after YOU launched the instance): ALPTDG_DUA_CONFIRMED=yes bash $(dirname "$0")/2_run_on_lambda.sh"
