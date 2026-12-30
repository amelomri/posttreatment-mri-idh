#!/usr/bin/env bash
# FREEZE the amendment and write the lock (Mac only; no Lambda). Refuses unless:
#   - CHECKS_ABLATION.md says ALL CHECKS PASSED for the CURRENT code (same code_sha256);
#   - the amendment carries the approval line.
# Then: read-only frozen copy inputs/AMENDMENT_ablation_frozen.md (the dated amendment is made read-only too),
# inputs/ablation_lock.json (g12.lock: SHA-256 of the frozen amendment, of the code and of every input table),
# inputs/SHA256SUMS_inputs, and a verification of the lock.
# Already frozen: refused. A re-freeze (only after a dated decision) keeps the old lock and frozen copy:
#   REFREEZE="<reason>" bash freeze_ablation.sh
set -euo pipefail
source "$(dirname "$0")/../config.sh"
AM="$PROJECT_LOCAL/AMENDMENT_ablation_20261228.md"
I="$BUNDLE/inputs"
ENVV=(env G12_INPUTS="$I" G12_KIT="$KIT_LOCAL" G12_PROJECT="$PROJECT_LOCAL")
pyk() { "${ENVV[@]}" "$PY_MAC" -I -B -c "import sys; sys.path.insert(0, '$KIT_LOCAL'); $1"; }
CODE=$(pyk "from g12.common import code_sha256; print(code_sha256())")
grep -q "ALL CHECKS PASSED" "$KIT_LOCAL/CHECKS_ABLATION.md" || { echo "CHECKS_ABLATION.md: not ALL CHECKS PASSED. Nothing frozen."; exit 1; }
grep -q "code_sha256 $CODE" "$KIT_LOCAL/CHECKS_ABLATION.md" || { echo "the code changed after the checks (code $CODE): run mac/check_cpu.py again. Nothing frozen."; exit 1; }
grep -q "^Approved by: Pr. Giansalvo Cirrincione on 28 December 2026 (reference: email of 28 December 2026)$" "$AM" \
  || { echo "approval line missing in $AM. Nothing frozen."; exit 1; }
if [[ -f "$I/ablation_lock.json" ]]; then
  [[ -n "${REFREEZE:-}" ]] || { echo "already frozen ($I/ablation_lock.json). Nothing changed."; exit 1; }
  ts=$(date +%Y%m%d_%H%M)
  mkdir -p "$BUNDLE/superseded_$ts"
  mv "$I/ablation_lock.json" "$I/AMENDMENT_ablation_frozen.md" "$I/SHA256SUMS_inputs" "$BUNDLE/superseded_$ts/"
  echo "$(date '+%F %T') re-freeze: $REFREEZE" > "$BUNDLE/superseded_$ts/REASON.txt"
  chmod u+w "$AM"
fi
cp "$AM" "$I/AMENDMENT_ablation_frozen.md"
chmod 444 "$I/AMENDMENT_ablation_frozen.md" "$AM"
FROZEN_AT=$(date '+%F %T %Z')
pyk "from g12.lock import main; sys.argv = ['lock', '--write', '--prereg', '$I/AMENDMENT_ablation_frozen.md', '--out', '$I/ablation_lock.json', '--frozen-at', '$FROZEN_AT']; main()"
( cd "$I" && find . -maxdepth 1 -type f ! -name SHA256SUMS_inputs ! -name '.*' | sed 's|^\./||' | sort | xargs shasum -a 256 > SHA256SUMS_inputs )
chmod 444 "$I/ablation_lock.json" "$I/SHA256SUMS_inputs"
pyk "from g12.lock import main; sys.argv = ['lock', '--verify']; main()"
echo
echo "FROZEN $FROZEN_AT"
echo "  amendment  $(shasum -a 256 "$I/AMENDMENT_ablation_frozen.md" | cut -c1-64)  (= $(shasum -a 256 "$AM" | cut -c1-64) dated copy)"
echo "  lock       $(shasum -a 256 "$I/ablation_lock.json" | cut -c1-64)  ablation_lock.json"
echo "  inputs     $(shasum -a 256 "$I/SHA256SUMS_inputs" | cut -c1-64)  SHA256SUMS_inputs"
echo "  code       $CODE"
