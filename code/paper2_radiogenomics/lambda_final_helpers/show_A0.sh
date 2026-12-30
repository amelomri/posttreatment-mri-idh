#!/usr/bin/env bash
# SHOW THE REAL A0 RESULT of the current L2 run (read-only; you run it on the Mac). watch_final.sh / status_final.sh
# can print "A0 ...: PASSED" when A0 failed (they search a0_result.json for '"passed": true', which also matches
# step 1). This script prints, for every instance of the run, the A0 verdict and step table from A0/A0_REPORT.md,
# and the top-level "passed" field of A0/a0_result.json.
# Source: through SSH to an ACTIVE instance of the run (all run folders are on amel-filesystem); if none is active,
# from the Mac copy (~/paper2_final_results/L2/<run>/runs). Lambda API: read-only status call only (as status_final.sh).
# Not part of the frozen kit (lambda_final is not changed).
#   bash ~/paper2_radiogenomics/lambda_final_helpers/show_A0.sh
set -uo pipefail
source ~/paper2_radiogenomics/lambda_final/config.sh
api() { "$PY_MAC" "${SHOW_A0_API_PY:-$API_PY}" "$@"; }   # SHOW_A0_API_PY: rehearsal only (stub)
M=$(session_file main); [[ -f "$M" ]] || { echo "no main session: nothing launched"; exit 1; }
RUN_ID=$(grep '^RUN_ID=' "$M" | cut -d= -f2)
echo "run $RUN_ID"
SHOW='for r in '"${RUN_ID}"'_*; do
  [ -d "$r" ] || continue
  echo "=== ${r##*_}"
  if [ -f "$r/A0/A0_REPORT.md" ]; then
    sed -n "3p" "$r/A0/A0_REPORT.md"
    sed -n "/^| step/,/^$/p" "$r/A0/A0_REPORT.md"
    printf "top-level passed in a0_result.json: "
    python3 -c "import json,sys; print(json.load(open(sys.argv[1]))[\"passed\"])" "$r/A0/a0_result.json" 2>/dev/null || echo "(not readable)"
  else
    echo "(A0 not finished yet)"
  fi
done'
for w in "${WORKERS[@]}"; do
  f=$(session_file "$w"); [[ -f "$f" ]] && grep -q "^RUN_ID=$RUN_ID$" "$f" || continue
  read -r st ip _ _ < <(api instance "$(grep '^INSTANCE_ID=' "$f" | cut -d= -f2)")
  [[ "$st" == active ]] || continue
  if out=$(ssh $SSH_OPTS "ubuntu@$ip" "cd ~/$REMOTE_B/runs && $SHOW" 2>/dev/null); then
    echo "(read on amel-filesystem through the active instance $w)"; echo "$out"; exit 0
  fi
done
D="$MAC_RESULTS/$RUN_ID/runs"
echo "(no active instance of the run reachable: Mac copy $D)"
[[ -d "$D" ]] || { echo "no Mac copy yet"; exit 1; }
( cd "$D" && eval "$SHOW" )
