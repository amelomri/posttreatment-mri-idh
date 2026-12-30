#!/usr/bin/env bash
# Step 5: patient-level provenance of the automatic masks, preprocessed crops, segmentation errors, image audit (CPU).
#   Lambda: start only when step 4 has finished ALL scans (a scan cached before its masks exist never gets M1/M2).
#   EXPERT_ONLY=1 (laptop, Gate 0): no nnU-Net masks; cache with the expert masks only (marked expert_only and rebuilt
#   by the full run on Lambda); no segmentation-error analysis.
source "$(dirname "$0")/common.sh"
# which patients the segmentation fold models saw (patient level; scan matches cached by step 3) -> OOF mask + clean
$PY -m radiogenomics.brats_overlap "${BRATS_MATCH[@]}" --jobs "${JOBS:-16}"
$PY -m radiogenomics.audit provenance
if [[ -n "${EXPERT_ONLY:-}" ]]; then
  $PY -m radiogenomics.preprocess --jobs "${JOBS:-16}" --expert-only
else
  $PY -m radiogenomics.preprocess --jobs "${JOBS:-16}"
  $PY -m radiogenomics.error_analysis             # segmentation error types vs expert masks (RQ3)
fi
$PY -m radiogenomics.audit images --jobs "${JOBS:-16}" || echo "IMAGE AUDIT: identical images across patients, see above"
$PY -m radiogenomics.freeze
