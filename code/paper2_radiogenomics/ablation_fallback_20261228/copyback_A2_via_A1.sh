#!/usr/bin/env bash
# FALLBACK COPY-BACK FOR A2 (Amel runs it). Prepared 28 Dec 2026; NOT part of the frozen kit, which it only reads.
# Use it ONLY if this has failed 3 times:
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/copyback_ablation.sh A2
# (on 28 Dec A2's SSH server refused most outside logins: "Exceeded MaxStartups"; its run was healthy).
#
# A2 writes its run folders to amel-filesystem, which every instance of the campaign mounts. copyback_ablation.sh
# reads them through A2; this script reads THE SAME folders through the A1 instance instead, read-only (rsync and
# sha256sum on A1; nothing is written on A1 or on amel-filesystem):
#   ~/amel-filesystem/paper2/ablation/abl_20261228/A2/runs/   (rehearsal + full run of A2)
#   ~/amel-filesystem/paper2/ablation/abl_20261228/claims/    (the campaign's claims records)
#   A2's rehearsal claims folders (claims_*)
# into the same Mac folder as copyback_ablation.sh (~/paper2_ablation_results/abl_20261228/A2/), with the same checks:
# every file against the SHA256SUMS written by A2, each SHA256SUMS against its copy on amel-filesystem, and the end
# markers RUN_DONE, READY_FOR_COPY.txt, SYNC_VERIFIED.txt. Only then it writes the same VERIFIED_ON_MAC_<run>.txt (so
# terminate_ablation.sh A2 accepts it) and prints the same VERIFIED message. It never terminates, stops or launches
# anything; it does not contact A2.
#   bash ~/paper2_radiogenomics/ablation_fallback_20261228/copyback_A2_via_A1.sh
#   VIA=A3 bash ~/paper2_radiogenomics/ablation_fallback_20261228/copyback_A2_via_A1.sh   (only if A1 is gone)
set -uo pipefail
KIT=~/paper2_radiogenomics/lambda_ablation_20261228/kit
source "$KIT/config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }

VIA=$(tag_of "${VIA:-A1}")
[[ "$VIA" == A1 || "$VIA" == A3 ]] || { echo "VIA must be A1 or A3 (the instance to read through)"; exit 1; }
SF="$MAC_RESULTS/.session_A2"
SFV="$MAC_RESULTS/.session_$VIA"
[[ -f "$SF" ]] || { echo "no session $SF"; exit 1; }
[[ -f "$SFV" ]] || { echo "no session $SFV"; exit 1; }
VIA_ID=$(source "$SFV"; echo "$INSTANCE_ID")
source "$SF"                                     # A2: INSTANCE_ID, RUN_ID, VARIANTS, REMOTE_BASE, ...
[[ "$VARIANTS" == A2 && "$REMOTE_BASE" == "$CAMP_BASE/A2" ]] \
  || { echo "unexpected A2 session file ($VARIANTS, $REMOTE_BASE): nothing done"; exit 1; }
D="$MAC_RESULTS/$CAMPAIGN/$(tag_of "$VARIANTS")"
if [[ -f "$D/VERIFIED_ON_MAC_$RUN_ID.txt" ]]; then
  cat "$D/VERIFIED_ON_MAC_$RUN_ID.txt"
  echo "A2 is already verified on the Mac: the fallback is not needed. Nothing done."
  exit 0
fi

read -r st2 _ _ _ < <(api instance "$INSTANCE_ID")
say "A2 instance $INSTANCE_ID is $st2 (not contacted: its results are read from amel-filesystem through $VIA)"
read -r stv ip _ fsv < <(api instance "$VIA_ID")
[[ "$stv" == active ]] || { echo "$VIA instance $VIA_ID is $stv: cannot read through it. Nothing done."; exit 1; }
[[ ",$fsv," == *",amel-filesystem,"* ]] || { echo "$VIA instance has no amel-filesystem ($fsv). Nothing done."; exit 1; }
say "reading A2's results through $VIA ($VIA_ID, $ip), read-only"

mkdir -p "$D/runs" "$D/claims"
SSHO="ssh $SSH_OPTS"
ok=1
copied=0
for t in 1 2 3; do
  if rsync -a --partial -e "$SSHO" "ubuntu@$ip:~/$REMOTE_BASE/runs/" "$D/runs/"; then copied=1; break; fi
  say "copy through $VIA failed (attempt $t of 3); retrying in 20 s"; sleep 20
done
[[ $copied == 1 ]] || { echo "copy of the run folders through $VIA failed: do NOT terminate the A2 instance"; exit 1; }
rsync -a -e "$SSHO" "ubuntu@$ip:~/$CAMP_BASE/claims/" "$D/claims/" || { say "copy of the campaign claims failed"; ok=0; }
rsync -a -e "$SSHO" --include 'claims_*/***' --exclude '*' "ubuntu@$ip:~/$REMOTE_BASE/" "$D/" 2>/dev/null
n_all=0
n_runs=0
for R in "$D"/runs/*/; do
  R="${R%/}"; b=$(basename "$R"); n_runs=$((n_runs + 1))
  if [[ ! -f "$R/SHA256SUMS" ]]; then say "NO SHA256SUMS in $b"; ok=0; continue; fi
  n=$(wc -l < "$R/SHA256SUMS" | tr -d ' '); n_all=$((n_all + n))
  rs=$($SSHO "ubuntu@$ip" "sha256sum ~/$REMOTE_BASE/runs/$b/SHA256SUMS" 2>/dev/null | cut -c1-64)
  if [[ "$rs" != "$(shasum -a 256 "$R/SHA256SUMS" | cut -c1-64)" ]]; then say "SHA256SUMS of $b differs from the copy on amel-filesystem"; ok=0; fi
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
  echo "$(date '+%F %T') run $RUN_ID, instance $INSTANCE_ID: $n_all files in $n_runs run folders copied to $D and verified on the Mac (SHA-256); read from amel-filesystem through instance $VIA ($VIA_ID), fallback copy-back" \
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
