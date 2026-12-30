#!/usr/bin/env bash
# FREEZE THE AMENDMENT (Mac only; you run it ONLY after the supervisors' approval; no git, nothing pushed):
#   APPROVED=yes APPROVAL="<who, date>" bash ~/paper2_radiogenomics/lambda_amend/mac/freeze_amendment.sh
# 1. drafts/AMENDMENT_DRAFT_2026-12-03.md -> appended to PREREGISTRATION.md as the section "## Amendment to protocol v6"
#    (DRAFT line replaced by the approval line; heading levels shifted down by one); refused if already present;
# 2. mac/freeze_amend.sh: dated read-only copy of PREREGISTRATION.md + SHA-256, code snapshot of lambda_amend, lock
#    (code incl. nnunet/ scripts and case lists, inputs, split) in ~/paper2_amend_bundle/inputs;
# 3. SHA-256 of Paper 1's code used by amendment A (brats_pipeline, nnU-Net fork), recorded with the freeze;
# 4. DECISIONS_LOG.md entry with every SHA-256. Nothing is uploaded or launched.
set -euo pipefail
[[ "${APPROVED:-}" == yes && -n "${APPROVAL:-}" ]] || { echo "Refused: APPROVED=yes APPROVAL=\"<who, date>\" bash $0"; exit 1; }
source "$(dirname "$0")/../config.sh"
PRE="$PROJECT_LOCAL/PREREGISTRATION.md"; DR="$PROJECT_LOCAL/drafts/AMENDMENT_DRAFT_2026-12-03.md"
grep -q "^## Amendment to protocol v6" "$PRE" && { echo "the amendment is already in PREREGISTRATION.md: nothing done"; exit 1; }
[[ -f "$DR" ]] || { echo "missing $DR"; exit 1; }
python3 - "$DR" "$PRE" "$APPROVAL" <<'PY'
import sys
src, pre, who = sys.argv[1], sys.argv[2], sys.argv[3]
out = []
for l in open(src).read().splitlines():
    if l.startswith("**DRAFT"):                      # only the status marker changes; the rest of the line is kept
        rest = l.split("**", 2)[2] if l.count("**") >= 2 else ""
        l = (f"**Approved: {who}. Frozen with the dated copy of this file (SHA-256 in the lock and in DECISIONS_LOG.md).**"
             + rest)
    elif l.startswith("## "):
        l = "### " + l[3:]
    elif l.startswith("# "):
        l = "## " + l[2:]
    out.append(l)
with open(pre, "a") as f:
    f.write("\n\n" + "\n".join(out) + "\n")
PY
OUT=$(bash "$KIT_LOCAL/mac/freeze_amend.sh")
echo "$OUT"
P1SHA=$(cd ~/paper_cmig/run_kit/tools && find code/brats_pipeline nnUNet-master_copy -type f ! -path '*__pycache__*' ! -path '*/.git/*' \
        -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1)
PSHA=$(echo "$OUT" | sed -n 's/.*frozen copy SHA-256: //p'); CSHA=$(echo "$OUT" | sed -n 's/.*code SHA-256 (exact code[^:]*: //p')
cat >> "$PROJECT_LOCAL/DECISIONS_LOG.md" <<EOF

## $(date '+%Y-%m-%d %H:%M %Z'): amendment to protocol v6 approved and frozen (after the development results, before any held-out or external evaluation)
- Approval: $APPROVAL. Text: drafts/AMENDMENT_DRAFT_2026-12-03.md, appended to PREREGISTRATION.md ("## Amendment to protocol v6").
- Frozen copy SHA-256 $PSHA; code SHA-256 (lambda_amend incl. nnunet/ scripts and case lists) $CSHA; Paper 1 code
  for amendment A (brats_pipeline + nnU-Net fork, content hash) $P1SHA; lock ~/paper2_amend_bundle/inputs/amend_lock.json.
EOF
echo "Paper 1 code content SHA-256: $P1SHA"
echo "DECISIONS_LOG.md updated. Next: the launch commands in lambda_amend/PREFLIGHT_AMEND.md (you run them)."
