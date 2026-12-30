#!/usr/bin/env bash
# COPY-BACK (Amel runs it; it only reads on the instance): copies this instance's run folders from amel-filesystem to
# the Mac (rehearsal + full run: every fit's out-of-fold predictions and checkpoint, both deterministic passes with one
# row per fit, logs, FITS_INDEX.csv) and the campaign's claims records, then checks EVERY file against the SHA256SUMS
# written on the instance. Only when the run has ended (RUN_DONE, READY_FOR_COPY, SYNC_VERIFIED) and every file is
# verified does it write VERIFIED_ON_MAC_<run>.txt and say that the instance may be terminated
# (terminate_ablation.sh refuses without that file). It never terminates anything.
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/copyback_ablation.sh A1
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
SF="$MAC_RESULTS/.session_$(tag_of "${1:?usage: copyback_ablation.sh A1|A2|A3|A1,A3|A1,A2,A3}")"
[[ -f "$SF" ]] || { echo "no session $SF"; exit 1; }
source "$SF"
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
[[ "$st" == active ]] || { echo "instance $INSTANCE_ID is $st: it cannot be read now (the results stay on amel-filesystem ~/$REMOTE_BASE/runs)"; exit 1; }
D="$MAC_RESULTS/$CAMPAIGN/$(tag_of "$VARIANTS")"
mkdir -p "$D/runs" "$D/claims"
SSHO="ssh $SSH_OPTS"
ok=1
copied=0
for t in 1 2 3; do
  if rsync -a --partial -e "$SSHO" "ubuntu@$ip:~/$REMOTE_BASE/runs/" "$D/runs/"; then copied=1; break; fi
  say "copy failed (attempt $t of 3); retrying in 20 s"; sleep 20
done
[[ $copied == 1 ]] || { echo "copy of the run folders failed: do NOT terminate the instance"; exit 1; }
rsync -a -e "$SSHO" "ubuntu@$ip:~/$CAMP_BASE/claims/" "$D/claims/" || { say "copy of the campaign claims failed"; ok=0; }
rsync -a -e "$SSHO" --include 'claims_*/***' --exclude '*' "ubuntu@$ip:~/$REMOTE_BASE/" "$D/" 2>/dev/null
n_all=0
n_runs=0
for R in "$D"/runs/*/; do
  R="${R%/}"; b=$(basename "$R"); n_runs=$((n_runs + 1))
  if [[ ! -f "$R/SHA256SUMS" ]]; then say "NO SHA256SUMS in $b"; ok=0; continue; fi
  n=$(wc -l < "$R/SHA256SUMS" | tr -d ' '); n_all=$((n_all + n))
  rs=$($SSHO "ubuntu@$ip" "sha256sum ~/$REMOTE_BASE/runs/$b/SHA256SUMS" 2>/dev/null | cut -c1-64)
  if [[ "$rs" != "$(shasum -a 256 "$R/SHA256SUMS" | cut -c1-64)" ]]; then say "SHA256SUMS of $b differs from the instance's copy"; ok=0; fi
  if ( cd "$R" && shasum -a 256 -c --quiet SHA256SUMS ); then say "verified: $b ($n files)"
  else say "CHECKSUM DIFFERENCES in $b"; ok=0; fi
done
REAL="$D/runs/$RUN_ID"
done_ok=1
for f in RUN_DONE READY_FOR_COPY.txt SYNC_VERIFIED.txt; do
  [[ -f "$REAL/$f" ]] || { say "$f not in $RUN_ID yet (run still going, or its final copy not finished)"; done_ok=0; }
done
[[ -f "$REAL/RUN_DONE" ]] && say "run: $(cat "$REAL/RUN_DONE")"
[[ -f "$REAL/REHEARSAL_REPORT.md" ]] && say "$(grep -m1 'Rehearsal:' "$REAL/REHEARSAL_REPORT.md")"
[[ -f "$REAL/ABLATION_RUN_SUMMARY.md" ]] && sed -n 1,6p "$REAL/ABLATION_RUN_SUMMARY.md"
if [[ $ok == 1 && $done_ok == 1 && $n_all -gt 0 ]]; then
  echo "$(date '+%F %T') run $RUN_ID, instance $INSTANCE_ID: $n_all files in $n_runs run folders copied to $D and verified on the Mac (SHA-256)" \
    > "$D/VERIFIED_ON_MAC_$RUN_ID.txt"
  echo
  echo "VERIFIED: every file was copied to $D and checked (SHA-256)."
  echo "The instance $INSTANCE_ID MAY NOW BE TERMINATED (you do it):"
  echo "  bash $KIT_LOCAL/mac/terminate_ablation.sh $VARIANTS"
else
  echo
  echo "NOT VERIFIED, or the run has not ended: do NOT terminate the instance. Run this script again later."
  exit 1
fi
