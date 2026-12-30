#!/usr/bin/env bash
# STEP 4 (Mac only; no git, nothing is pushed anywhere). Part B steps 1-2:
#   1. PREREGISTRATION.md filled in (Gate 0 criteria, Gate 1, Gate 2; final split SHA-256, duplicate decisions,
#      counts, date and time)
#   2. FROZEN: a dated, read-only copy  ~/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_<date_time>.md
#      and a code snapshot archive next to it; their SHA-256 and the date and time are recorded (this replaces a commit)
#   3. lock file <results>/gate0_lock.json (frozen copy, PREREGISTRATION.md, code, split and tables SHA-256) and a check
#      that everything matches. After this, no criterion, model or setting may change.
#   bash ~/paper2_radiogenomics/lambda_gate0/mac/4_prereg_freeze.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
RUN_ID=$(cat "$MAC_RESULTS/CURRENT_RUN"); D="$MAC_RESULTS/$RUN_ID"; O="$D/outputs"
PY=~/venvs/gate0/bin/python
[[ -f "$D/REPORT_1.md" && -f "$D/FINAL_SPLIT_PATH" ]] || { echo "run 3_part_a_report.sh first"; exit 1; }
SPLIT=$(cat "$D/FINAL_SPLIT_PATH"); FEAS="$DATACHECK/out/appendixB_final_$RUN_ID"
export PYTHONPATH="$KIT_LOCAL" G0_PROJECT="$PROJECT_LOCAL" G0_RUN="$D" G0_BASE="$BUNDLE" G0_PREREG="$PROJECT_LOCAL/PREREGISTRATION.md"
say() { echo; echo "== $*"; }
[[ ! -f "$D/PREREG_FROZEN.md" ]] || { echo "already frozen for this run:"; cat "$D/PREREG_FROZEN.md"; exit 0; }

say "1. PREREGISTRATION.md"
if grep -q "\[\[FINAL_SPLIT_SHA256\]\]" "$PROJECT_LOCAL/PREREGISTRATION.md"; then
  "$PY" "$KIT_LOCAL/mac/finalize_prereg.py" --run "$D" --split "$SPLIT" --feas "$FEAS"
else
  echo "PREREGISTRATION.md is already filled in, but this run has no frozen copy: stop (check by hand)"; exit 1
fi
grep -q "\[\[" "$PROJECT_LOCAL/PREREGISTRATION.md" && { echo "placeholders left in PREREGISTRATION.md: stop"; exit 1; }

say "2. frozen, dated copy and code snapshot (no git)"
STAMP=$(date '+%Y%m%d_%H%M%S'); WHEN=$(date '+%Y-%m-%d %H:%M:%S %Z')
FZ="$PROJECT_LOCAL/preregistration_frozen"; mkdir -p "$FZ"
COPY="$FZ/PREREGISTRATION_$STAMP.md"
cp "$PROJECT_LOCAL/PREREGISTRATION.md" "$COPY"; chmod 444 "$COPY"
SNAP="$FZ/gate0_code_$STAMP.tar.gz"
tar -czf "$SNAP" -C "$PROJECT_LOCAL" --exclude '__pycache__' --exclude '.DS_Store' \
    lambda_gate0/g0 lambda_gate0/configs lambda_gate0/mac lambda_gate0/remote src/radiogenomics PREREGISTRATION.md
chmod 444 "$SNAP"
cp "$COPY" "$D/"; chmod 444 "$D/$(basename "$COPY")"
COPY_SHA=$(shasum -a 256 "$COPY" | cut -d' ' -f1); SNAP_SHA=$(shasum -a 256 "$SNAP" | cut -d' ' -f1)
( cd "$FZ" && shasum -a 256 "$(basename "$COPY")" "$(basename "$SNAP")" > "SHA256_$STAMP.txt" && chmod 444 "SHA256_$STAMP.txt" )
echo "   $COPY"
echo "   SHA-256 $COPY_SHA   frozen $WHEN"

say "3. lock file and check"
cd "$KIT_LOCAL"
"$PY" -m g0.lock --frozen "$COPY" --frozen-at "$WHEN" --code-snapshot "$SNAP" --tables "$O/tables" --split "$SPLIT" \
      --prereg "$PROJECT_LOCAL/PREREGISTRATION.md" --out "$D/gate0_lock.json" > /dev/null
G0_LOCK="$D/gate0_lock.json" GATE0_APPROVED=yes "$PY" -m g0.gate0 --verify-lock --tables "$O/tables" --split "$SPLIT"
want=$("$PY" -c "import json; print(json.load(open('$O/split/FINAL.json'))['splits_json_sha256'])")
cat > "$D/PREREG_FROZEN.md" <<EOF
# PREREGISTRATION.md frozen ($WHEN; no git, nothing pushed)
- frozen copy (read-only): $COPY
- frozen copy SHA-256: $COPY_SHA
- date and time: $WHEN
- code snapshot: $SNAP (SHA-256 $SNAP_SHA)
- code SHA-256 (Gate 0 code files): $("$PY" -c "import json; print(json.load(open('$D/gate0_lock.json'))['code_sha256'])")
- final split: $SPLIT (SHA-256 $want)
- lock: $D/gate0_lock.json
Next (Part B Gate 0, true labels): GATE0_APPROVED=yes bash $KIT_LOCAL/mac/5_gate0_true.sh
EOF
cat "$D/PREREG_FROZEN.md"
