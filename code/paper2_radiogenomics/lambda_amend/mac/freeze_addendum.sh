#!/usr/bin/env bash
# FREEZE THE ADDENDUM OF 6-7 DECEMBER 2026 (QC failures; E and K-c at the final evaluation). Mac only; no git,
# nothing uploaded or launched; no held-out or external file is read.
#   APPROVED=yes APPROVAL="<who, date>" bash ~/paper2_radiogenomics/lambda_amend/mac/freeze_addendum.sh
# 1. refuses unless the draft is byte-identical to the version sent to the supervisors (EXPECT_MD, EXPECT_PDF);
# 2. frozen addendum text = the draft with only the status marker changed (title without "DRAFT", headings shifted
#    down by one), appended to PREREGISTRATION.md; dated read-only copies of the addendum, of the confirmed draft and
#    its PDF, and of the whole PREREGISTRATION.md, with SHA-256;
# 3. lock rewritten (same code, split and inputs; new frozen pre-registration; the addendum SHA-256 recorded in it)
#    and verified; the previous lock is kept next to the bundle;
# 4. DECISIONS_LOG.md entry with every SHA-256.
set -euo pipefail
[[ "${APPROVED:-}" == yes && -n "${APPROVAL:-}" ]] || { echo "Refused: APPROVED=yes APPROVAL=\"<who, date>\" bash $0"; exit 1; }
source "$(dirname "$0")/../config.sh"
EXPECT_MD=005dc7896673f97006d5031d675b2b1dd9104ad1ab299a19413eddcbf81692b7
EXPECT_PDF=4fd6fb46de3204a8bf0ea6d8d0cccd8decf3a7c773fe8e55421a8e74117b320f
EXPECT_CODE=085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488
PRE="$PROJECT_LOCAL/PREREGISTRATION.md"; FZ="$PROJECT_LOCAL/preregistration_frozen"; I="$BUNDLE/inputs"
DR="$PROJECT_LOCAL/drafts/ADDENDUM_DRAFT_2026-12-06_QC_and_E_Kc.md"; DP="${DR%.md}.pdf"
HEAD="## Addendum to the amendment of protocol v6: QC failures; E and K-c at the final evaluation"
grep -qF "$HEAD" "$PRE" && { echo "the addendum is already in PREREGISTRATION.md: nothing done"; exit 1; }
[[ "$(shasum -a 256 "$DR" | cut -d' ' -f1)" == "$EXPECT_MD" ]] || { echo "draft differs from the confirmed version: refused"; exit 1; }
[[ "$(shasum -a 256 "$DP" | cut -d' ' -f1)" == "$EXPECT_PDF" ]] || { echo "PDF differs from the confirmed version: refused"; exit 1; }
CODE_SHA=$(PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -c "from g12.common import code_sha256; print(code_sha256())")
[[ "$CODE_SHA" == "$EXPECT_CODE" ]] || { echo "amendment code changed since its freeze ($CODE_SHA): refused"; exit 1; }
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify      # the current lock must be intact first
STAMP=$(date +%Y%m%d_%H%M%S); WHEN=$(date '+%Y-%m-%d %H:%M:%S %Z')
# rollback on any failure below: PREREGISTRATION.md, the lock and the bundle's frozen pre-registration are restored
SAVE="$BUNDLE/rollback_addendum_$STAMP"; mkdir -p "$SAVE"
cp -p "$PRE" "$SAVE/PREREGISTRATION.md"; cp -p "$I/amend_lock.json" "$I/PREREGISTRATION_amend_frozen.md" "$I/SHA256SUMS_inputs" "$SAVE/"
trap 'echo "FAILED: restoring PREREGISTRATION.md and the lock"; cp -p "$SAVE/PREREGISTRATION.md" "$PRE";
      rm -f "$I/amend_lock.json" "$I/PREREGISTRATION_amend_frozen.md";
      cp -p "$SAVE/amend_lock.json" "$SAVE/PREREGISTRATION_amend_frozen.md" "$SAVE/SHA256SUMS_inputs" "$I/"' ERR
FA="$FZ/ADDENDUM_20261207_frozen_$STAMP.md"
python3 - "$DR" "$FA" "$APPROVAL" "$WHEN" "$HEAD" <<'PY'
import sys
src, dst, who, when, head = sys.argv[1:6]
out, n = [], 0
for l in open(src).read().splitlines():
    if l.startswith("# DRAFT addendum"):
        l = head + " (6 December 2026, revised 7 December 2026)"; n += 1
    elif l.startswith("**Status: DRAFT, NOT FROZEN, NOT BINDING.**"):
        l = (f"**Status: CONFIRMED AND FROZEN, BINDING ({who}; frozen {when}). Items 1 and 2 are adopted.**"
             + l[len("**Status: DRAFT, NOT FROZEN, NOT BINDING.**"):]); n += 1
    elif l.startswith("## "):
        l = "### " + l[3:]
    out.append(l)
assert n == 2, "status marker or title not found"
open(dst, "w").write("\n".join(out) + "\n")
PY
chmod 444 "$FA"
printf "\n\n" >> "$PRE"; cat "$FA" >> "$PRE"
cp "$DR" "$FZ/ADDENDUM_DRAFT_confirmed_$STAMP.md"; cp "$DP" "$FZ/ADDENDUM_DRAFT_confirmed_$STAMP.pdf"
chmod 444 "$FZ/ADDENDUM_DRAFT_confirmed_$STAMP.md" "$FZ/ADDENDUM_DRAFT_confirmed_$STAMP.pdf"
ASHA=$(shasum -a 256 "$FA" | cut -d' ' -f1)
COPY="$FZ/PREREGISTRATION_addendum_$STAMP.md"
{ echo "<!-- Addendum freeze: $WHEN; addendum SHA-256 $ASHA; code SHA-256 $CODE_SHA (amendment code, unchanged; g12.common.code_sha256); split v2 70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2 -->"
  cat "$PRE"; } > "$COPY"
chmod 444 "$COPY"
PSHA=$(shasum -a 256 "$COPY" | cut -d' ' -f1)
( cd "$FZ" && shasum -a 256 "$(basename "$COPY")" "$(basename "$FA")" "ADDENDUM_DRAFT_confirmed_$STAMP.md" \
    "ADDENDUM_DRAFT_confirmed_$STAMP.pdf" > "SHA256_addendum_$STAMP.txt" && chmod 444 "SHA256_addendum_$STAMP.txt" )
# lock: previous one kept outside inputs/ (not uploaded, not hashed); new one written and verified
OLDL=$(shasum -a 256 "$I/amend_lock.json" | cut -d' ' -f1)
cp -p "$I/amend_lock.json" "$BUNDLE/amend_lock.before_addendum_$STAMP.json"
cp -p "$I/PREREGISTRATION_amend_frozen.md" "$BUNDLE/PREREGISTRATION_amend_frozen.before_addendum_$STAMP.md"
rm -f "$I/PREREGISTRATION_amend_frozen.md"; cp "$COPY" "$I/PREREGISTRATION_amend_frozen.md"
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --write --prereg "$I/PREREGISTRATION_amend_frozen.md" \
  --out "$I/amend_lock.json" --frozen-at "$WHEN"
"$PY_MAC" - "$I/amend_lock.json" "$(basename "$FA")" "$ASHA" "$WHEN" "$APPROVAL" "$OLDL" <<'PY'
import json, sys
p, name, sha, when, who, old = sys.argv[1:7]
d = json.load(open(p))
d["addendum_20261207"] = dict(file=name, sha256=sha, frozen_at=when, approval=who,
                              confirmed_draft_md_sha256="005dc7896673f97006d5031d675b2b1dd9104ad1ab299a19413eddcbf81692b7",
                              confirmed_draft_pdf_sha256="4fd6fb46de3204a8bf0ea6d8d0cccd8decf3a7c773fe8e55421a8e74117b320f")
d["previous_lock_sha256"] = old
json.dump(d, open(p, "w"), indent=1)
PY
( cd "$I" && find . -type f ! -name SHA256SUMS_inputs ! -name '.DS_Store' | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
G12_INPUTS="$I" PYTHONPATH="$KIT_LOCAL" "$PY_MAC" -m g12.lock --verify
LSHA=$(shasum -a 256 "$I/amend_lock.json" | cut -d' ' -f1)
cat > "$FZ/ADDENDUM_FROZEN_$STAMP.md" <<EOF
# Addendum of 6-7 December 2026 frozen ($WHEN; no git, nothing pushed)
- approval: $APPROVAL
- frozen addendum (read-only): $FA
- frozen addendum SHA-256: $ASHA
- confirmed draft (read-only copies): ADDENDUM_DRAFT_confirmed_$STAMP.md ($EXPECT_MD), .pdf ($EXPECT_PDF)
- PREREGISTRATION.md frozen copy (read-only): $COPY
- PREREGISTRATION.md frozen copy SHA-256: $PSHA
- code SHA-256 (amendment code, unchanged): $CODE_SHA
- lock: $I/amend_lock.json, SHA-256 $LSHA (verified; previous lock $OLDL kept as $BUNDLE/amend_lock.before_addendum_$STAMP.json)
EOF
chmod 444 "$FZ/ADDENDUM_FROZEN_$STAMP.md"
cat >> "$PROJECT_LOCAL/DECISIONS_LOG.md" <<EOF

## $(date '+%Y-%m-%d %H:%M %Z'): addendum of 6-7 December 2026 confirmed and frozen (before any held-out or external access)
- Approval: $APPROVAL. Confirmed draft: drafts/ADDENDUM_DRAFT_2026-12-06_QC_and_E_Kc.md ($EXPECT_MD) and its PDF
  ($EXPECT_PDF), the versions sent to the supervisors.
- Frozen addendum: preregistration_frozen/$(basename "$FA"), SHA-256 $ASHA (the draft with only the status marker
  changed; title without "DRAFT"; headings one level down). Appended to PREREGISTRATION.md as "$HEAD".
- PREREGISTRATION.md frozen copy: preregistration_frozen/$(basename "$COPY"), SHA-256 $PSHA.
- Lock rewritten and verified: ~/paper2_amend_bundle/inputs/amend_lock.json, SHA-256 $LSHA (previous $OLDL, kept as
  ~/paper2_amend_bundle/amend_lock.before_addendum_$STAMP.json). Same code ($CODE_SHA), split and input tables; the
  addendum SHA-256 is recorded in the lock (key addendum_20261207).
- Wording rule confirmed: "potentially optimistic (not fully nested)" for the development E and K-c values in every
  new document. No held-out or external file was opened; nothing uploaded or launched.
EOF
trap - ERR; rm -rf "$SAVE"
cat "$FZ/ADDENDUM_FROZEN_$STAMP.md"
echo "DECISIONS_LOG.md updated."
