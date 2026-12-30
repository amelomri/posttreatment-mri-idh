#!/usr/bin/env bash
# Step 2: one row per scan over all cohorts (paths, genotype) + the PDGM <-> ALPTDG patient links. Check the printed
# counts against DATA.md before going on.
source "$(dirname "$0")/common.sh"
$PY -m radiogenomics.cohorts
