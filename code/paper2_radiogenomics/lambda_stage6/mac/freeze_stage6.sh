#!/usr/bin/env bash
# STEP 1 freeze (Mac only; no git, nothing pushed): PREREGISTRATION.md with the section "Final stage (stage 6)" is frozen as a
# dated read-only copy + SHA-256, with the code SHA-256 of the exact code that runs on Lambda; the lock and the input
# checksums are written into the bundle that go_stage6.sh uploads.
#   bash ~/paper2_radiogenomics/lambda_stage6/mac/freeze_stage6.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
PRE="$PROJECT_LOCAL/PREREGISTRATION.md"
grep -q "^## Final stage (stage 6)" "$PRE" || { echo "PREREGISTRATION.md has no section '## Final stage (stage 6)'"; exit 1; }
I="$BUNDLE/inputs"
[[ -f "$I/dev_scans.csv" ]] || { echo "run mac/prepare_bundle_stage6.py first"; exit 1; }
STAMP=$(date +%Y%m%d_%H%M%S); WHEN=$(date '+%Y-%m-%d %H:%M:%S %Z')
FZ="$PROJECT_LOCAL/preregistration_frozen"
CODE_SHA=$(PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -c "from g12.common import code_sha256; print(code_sha256())")
# the frozen copy records its own code hash in a header line (the working file is not changed)
COPY="$FZ/PREREGISTRATION_stage6_$STAMP.md"
{ echo "<!-- Stage 6 freeze: $WHEN; code SHA-256 $CODE_SHA (g12.common.code_sha256: lambda_stage6 g12/configs/remote, src/radiogenomics, configs/model.yaml + preprocessing.yaml, nnU-Net plans/dataset); split v2 70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2 -->"
  cat "$PRE"; } > "$COPY"
chmod 444 "$COPY"
PSHA=$(shasum -a 256 "$COPY" | cut -d' ' -f1)
TAR="$FZ/stage6_code_$STAMP.tar.gz"
tar -czf "$TAR" --exclude __pycache__ --exclude 'PREFLIGHT*' -C "$PROJECT_LOCAL" lambda_stage6 src/radiogenomics configs \
    models/nnunet_v1/plans.json models/nnunet_v1/dataset.json
chmod 444 "$TAR"
TSHA=$(shasum -a 256 "$TAR" | cut -d' ' -f1)
printf "%s  %s\n%s  %s\n" "$PSHA" "$(basename "$COPY")" "$TSHA" "$(basename "$TAR")" > "$FZ/SHA256_stage6_$STAMP.txt"
chmod 444 "$FZ/SHA256_stage6_$STAMP.txt"
rm -f "$I/PREREGISTRATION_stage6_frozen.md"; cp "$COPY" "$I/PREREGISTRATION_stage6_frozen.md"
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --write --prereg "$I/PREREGISTRATION_stage6_frozen.md" \
  --out "$I/stage6_lock.json" --frozen-at "$WHEN"
( cd "$I" && find . -type f ! -name SHA256SUMS_inputs ! -name '.DS_Store' | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify
cat > "$FZ/STAGE6_FROZEN_$STAMP.md" <<EOF
# PREREGISTRATION.md frozen for stage 6 (development part) ($WHEN; no git, nothing pushed)
- frozen copy (read-only): $COPY
- frozen copy SHA-256: $PSHA
- code SHA-256 (exact code that runs on Lambda; g12.common.code_sha256): $CODE_SHA
- code snapshot: $TAR (SHA-256 $TSHA)
- split v2 SHA-256: 70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2
- Gate 0 code SHA-256 (unchanged, for reference): 984e3953fe413274905defd7ebce05863064844737892d8108a867927a7bfc36
- lock: $I/stage6_lock.json (verified; checked again on the instance before any true-label training)
EOF
chmod 444 "$FZ/STAGE6_FROZEN_$STAMP.md"
cat "$FZ/STAGE6_FROZEN_$STAMP.md"
