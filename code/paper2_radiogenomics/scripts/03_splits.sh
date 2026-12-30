#!/usr/bin/env bash
# Step 3: duplicate-patient checks, then unified patient IDs, held-out set and 5 folds, then the split audit.
# Run ONCE; then fill PREREGISTRATION.md (SHA-256 of work/splits.json). splits.py refuses to overwrite the file.
#   a. scan matching to BraTS 2024 (reference masks on Lambda; on the laptop the CV-pool volumes, common.sh): one
#      BraTS patient matched by two project patients = the same person under two IDs (CPU, minutes; cached)
#   b. audit dups: clinical duplicate rule + lesion-position check -> work/suspected_links.csv (REVIEW the printout
#      and work/audit/duplicate_candidates.csv before going on: each suspected pair is kept in one fold)
#   c. the split (merges links + suspected pairs), d. audit splits: zero shared patients, class counts per fold
source "$(dirname "$0")/common.sh"
if [[ "${STAGE:-}" != "split" ]]; then
  $PY -m radiogenomics.brats_overlap "${BRATS_MATCH[@]}" --jobs "${JOBS:-16}"
  $PY -m radiogenomics.audit dups --jobs "${JOBS:-16}"
  echo "review the suspected duplicates above, then: STAGE=split bash scripts/03_splits.sh"
  exit 0
fi
$PY -m radiogenomics.splits
$PY -m radiogenomics.audit splits
$PY -m radiogenomics.brats_overlap "${BRATS_MATCH[@]}" --jobs "${JOBS:-16}"   # patient-level provenance (data checks)
$PY -m radiogenomics.data_checks                     # supervisor's data checks -> work/audit/data_checks.md
SPLITS=$($PY -c "from radiogenomics.io_utils import paths; print(paths()['work']['splits'])")
shasum -a 256 "$SPLITS" 2>/dev/null || sha256sum "$SPLITS"
$PY -m radiogenomics.freeze
