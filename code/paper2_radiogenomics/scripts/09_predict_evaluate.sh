#!/usr/bin/env bash
# Step 9 (once, at the end): predict the held-out (and external) scans with the models of scripts/grid.txt, then build
# the results tables. Models of E1 also give E4, models of E5 also give E3 and E6 (experiments.yaml model_from).
source "$(dirname "$0")/common.sh"
# the held-out set is opened here, once, after all choices are fixed (every access is logged in work/heldout_access.log)
export PAPER2_UNLOCK_HELDOUT=1
sed 's/#.*//' "${GRID:-$HERE/scripts/grid.txt}" | awk 'NF >= 3' | while read -r S V SEEDS; do
  case $S in E1) USE="E1 E4" ;; E5) USE="E5 E3" ;; *) USE=$S ;; esac
  for SEED in $SEEDS; do for U in $USE; do
    $PY -m radiogenomics.predict --setting $U --variant $V --seed $SEED < /dev/null
  done; done
  if [[ $S == E5 && ( $V == proposed || $V == abl5_expert_masks_only ) ]]; then
    for SEED in $SEEDS; do $PY -m radiogenomics.predict --setting E6 --variant $V --seed $SEED < /dev/null; done   # RQ3 masks
  fi
done
# $PY -m radiogenomics.predict --setting E7 --variant proposed --seed 0          # optional external test
HELDOUT=1 bash scripts/07_classical.sh
$PY -m radiogenomics.evaluate
$PY -m radiogenomics.freeze
