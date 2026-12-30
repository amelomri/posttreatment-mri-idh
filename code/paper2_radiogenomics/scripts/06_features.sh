#!/usr/bin/env bash
# Step 6: hand-crafted features for B1 and B2 (CPU), one table per mask source (+ .json with the PyRadiomics version
# and configuration). Gate 0 (laptop): expert masks (default). RQ3 (Lambda, after the nnU-Net masks):
#   MASKS=OOF bash scripts/06_features.sh, later MASKS="M1 M2:0 M2:1 M2:2 M2:3 M2:4" for the RQ3 tables
source "$(dirname "$0")/common.sh"
for MASK in ${MASKS:-expert}; do
  $PY -m radiogenomics.features --kind volumetric --mask "$MASK" --jobs "${JOBS:-16}"
  $PY -m radiogenomics.features --kind pyradiomics --mask "$MASK" --jobs "${JOBS:-16}"
done
$PY -m radiogenomics.freeze
