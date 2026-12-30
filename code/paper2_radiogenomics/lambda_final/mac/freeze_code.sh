#!/usr/bin/env bash
# CODE FREEZE of the final evaluation (Mac). Refused unless rehearsal_all.sh passed on exactly the current code
# (REHEARSAL_SUMMARY.md: ALL PASSED, code SHA-256 unchanged during the rehearsal and equal to the code now). Records the SHA-256 of the kit code (fin.common.
# code_sha256, the hash the final lock and A0 verify), of the Gate 0 kit copy and of the frozen amendment code; keeps a
# read-only archive of the kit; makes the kit files read-only; appends the record to DECISIONS_LOG.md (backup first).
# The final lock (code + label-free inputs + approved implementation addendum) is written after L1 (finalize_inputs).
#   bash ~/paper2_radiogenomics/lambda_final/mac/freeze_code.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
RH=~/paper2_final_rehearsal
SUM="$RH/REHEARSAL_SUMMARY.md"
grep -q "ALL PASSED" "$SUM" 2>/dev/null || { echo "$SUM: not ALL PASSED (run rehearsal_all.sh): freeze refused"; exit 1; }
REHEARSED=$(grep '^code_sha256_rehearsed:' "$SUM" | awk '{print $2}')
REPORTS=("$SUM" "$RH/part1/REHEARSAL_B_DEV.md" "$RH/part2a/REHEARSAL_PHASE_A.md" "$RH/part2b/REHEARSAL_PHASE_B.md")
STAMP=$(date +%Y%m%d_%H%M)
OUT=~/paper2_final_prelaunch/code_freeze_$STAMP
mkdir -p "$OUT"
CODE=$(cd "$KIT_LOCAL" && FIN_KIT="$KIT_LOCAL" "$PY_MAC" -c "import sys; sys.path.insert(0, '.'); from fin.common import code_sha256; print(code_sha256())")
[[ "$CODE" == "$REHEARSED" ]] || { echo "the code ($CODE) is not the rehearsed code ($REHEARSED): freeze refused"; exit 1; }
G0=$(cd "$KIT_LOCAL" && FIN_KIT="$KIT_LOCAL" FIN_G0_KIT="$PROJECT_LOCAL/lambda_gate0" "$PY_MAC" -c "import sys; sys.path.insert(0, '.'); from fin.lock import gate0_kit_sha; print(gate0_kit_sha())")
AM=$(G12_INPUTS="$AMEND_BUNDLE/inputs" PYTHONPATH="$PROJECT_LOCAL/lambda_amend" "$PY_MAC" -m g12.lock --verify)
( cd "$KIT_LOCAL" && find fin configs remote mac config.sh -type f \( -name '*.py' -o -name '*.yaml' -o -name '*.sh' -o -name '*.txt' \) \
  | grep -v __pycache__ | LC_ALL=C sort | xargs shasum -a 256 ) > "$OUT/kit_files_sha256.txt"
tar -C "$PROJECT_LOCAL" --exclude __pycache__ --exclude '*.pyc' --exclude .DS_Store -czf "$OUT/lambda_final.tar.gz" lambda_final
TAR=$(shasum -a 256 "$OUT/lambda_final.tar.gz" | cut -c1-64)
cat > "$OUT/CODE_FREEZE.json" <<EOF
{"frozen": "$(date '+%Y-%m-%d %H:%M:%S %Z')", "code_sha256": "$CODE", "gate0_kit_sha256": "$G0",
 "amendment_lock_verify": "$AM", "archive": "lambda_final.tar.gz", "archive_sha256": "$TAR",
 "rehearsal_reports": {"$(basename "${REPORTS[0]}")": "$(shasum -a 256 "${REPORTS[0]}" | cut -c1-64)",
                       "$(basename "${REPORTS[1]}")": "$(shasum -a 256 "${REPORTS[1]}" | cut -c1-64)",
                       "$(basename "${REPORTS[2]}")": "$(shasum -a 256 "${REPORTS[2]}" | cut -c1-64)",
                       "$(basename "${REPORTS[3]}")": "$(shasum -a 256 "${REPORTS[3]}" | cut -c1-64)"}}
EOF
chmod -R a-w "$OUT"
( cd "$KIT_LOCAL" && find fin configs remote mac config.sh -type f ! -path '*__pycache__*' -exec chmod a-w {} + )
LOG="$PROJECT_LOCAL/DECISIONS_LOG.md"
cp -p "$LOG" ~/paper2_final_prelaunch/DECISIONS_LOG.before_${STAMP}_codefreeze.md
cat >> "$LOG" <<EOF

## $(date '+%Y-%m-%d %H:%M') CET: final-evaluation code frozen (after the full rehearsal on development data)

Blind: no held-out or external label, prediction, image, mask or LOCKED table was opened.
- Rehearsal reports, all "ALL PASSED": part 1 (Phase B functions reproduce arm A 0.895, radiomics + age 0.876, volumes
  + age 0.914, age 0.764, every section C cell, E 0.788 -> 0.872), part 2a (Phase A on the Mac, two workers, claims,
  checksums, A0, filesystem check), part 2b (phase_b.py end to end on development stand-ins, independent
  cross-checks), all on this code version (REHEARSAL_SUMMARY.md). SHA-256 in CODE_FREEZE.json.
- **Kit code SHA-256 (fin.common.code_sha256, verified by the final lock and by A0 on every instance): \`$CODE\`**
- Gate 0 kit copy SHA-256: \`$G0\`; frozen amendment kit: $AM
- Archive: \`$OUT/lambda_final.tar.gz\` SHA-256 \`$TAR\`; per-file list kit_files_sha256.txt. Kit files made read-only.
- Next: after L1, the UCSD paths are filled into the label-free inputs and the final lock is written (code hash above
  + inputs + the approved implementation addendum). Any change of the code after this entry needs a dated amendment.
EOF
echo "code frozen: $CODE"
echo "record: $OUT/CODE_FREEZE.json; DECISIONS_LOG.md appended (backup in ~/paper2_final_prelaunch)"
