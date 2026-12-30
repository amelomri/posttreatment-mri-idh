#!/usr/bin/env bash
# RESULTS OF THE FINAL STAGE (development part) ON THE MAC (you run this when status_all_amend.sh shows every
# instance terminated):
#   1. copies from amel-filesystem (no checkpoints, no fold masks): the main run's folder, every helper's folder and
#      the claims, through any running instance; if none is running, a small instance is started ONLY to read the
#      filesystem, after you type yes, and terminated right after the copy;
#   2. verifies the checksums of every copied run folder;
#   also the independent nnU-Net run (amendment A) without checkpoints: masks of the development examinations, QC, logs;
#   3. Mac analysis (mac/analyse_amend.sh): thresholds from the deterministic predictions, radiomics on the independent
#      masks, C, D, E, K-c, J, execution summary draft -> ~/paper2_amend_results/FINAL/.
#   [INDEP_RUN=<nnunet run id>] bash ~/paper2_radiogenomics/lambda_amend/mac/results_amend.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
MAIN_RUN=$(grep '^RUN_ID=' "$MAC_RESULTS/.session" | cut -d= -f2)                  # B, eligible-fold pass (c)
DM="$MAC_RESULTS/$MAIN_RUN/run"; DH="$MAC_RESULTS/helpers"; M="$MAC_RESULTS/MERGED"
IND_RUN=""; [[ -f "$MAC_RESULTS/.session_indep" ]] && IND_RUN=$(grep '^RUN_ID=' "$MAC_RESULTS/.session_indep" | cut -d= -f2)
DI="$MAC_RESULTS/$IND_RUN/run"                                                        # B, independent pass (d)
[[ -z "${INDEP_RUN:-}" && -f "$MAC_RESULTS/.session_nnunet" ]] && INDEP_RUN=$(grep '^RUN_ID=' "$MAC_RESULTS/.session_nnunet" | cut -d= -f2)
mkdir -p "$DM" "$DH/runs" "$DH/claims"; [[ -n "$IND_RUN" ]] && mkdir -p "$DI"
copy() {   # copy <ip>
  local E="-e \"ssh $SSH_OPTS\" --exclude '*.pt' --exclude nnunet_inputs --exclude '*.part' --exclude 'M2_f*.nii.gz'"
  for i in 1 2 3; do eval rsync -a --partial $E "ubuntu@$1:~/$MAIN_BASE/runs/$MAIN_RUN/" "$DM/" && break; sleep 20; done
  [[ -n "$IND_RUN" ]] && for i in 1 2 3; do eval rsync -a --partial $E "ubuntu@$1:~/$MAIN_BASE/runs/$IND_RUN/" "$DI/" && break; sleep 20; done
  for i in 1 2 3; do eval rsync -a --partial $E "ubuntu@$1:~/$HELPER_BASE/runs/" "$DH/runs/" && break; sleep 20; done
  eval rsync -a --partial $E "ubuntu@$1:~/$HELPER_BASE/claims/" "$DH/claims/" 2>/dev/null
  if [[ -n "${INDEP_RUN:-}" ]]; then                  # amendment A: no checkpoint (it stays on amel-filesystem)
    mkdir -p "$MAC_RESULTS/nnunet_runs/$INDEP_RUN"
    for i in 1 2 3; do rsync -a --partial -e "ssh $SSH_OPTS" --exclude '*.pth' --exclude model_partial \
      "ubuntu@$1:~/$MAIN_BASE/nnunet_runs/$INDEP_RUN/" "$MAC_RESULTS/nnunet_runs/$INDEP_RUN/" && break; sleep 20; done
  fi
  for d in "$DM" ${IND_RUN:+"$DI"} "$DH"/runs/*; do
    [[ -f "$d/SHA256SUMS" ]] || { say "  $(basename "$d"): no SHA256SUMS yet"; continue; }
    grep -v -e '\.pt$' -e 'M2_f[0-4]\.nii\.gz$' "$d/SHA256SUMS" > "$d/.sums_nockpt"
    if ( cd "$d" && shasum -a 256 -c --quiet .sums_nockpt 2>/dev/null ); then say "  $(basename "$d"): checksums verified ($(wc -l < "$d/.sums_nockpt" | tr -d ' ') files)"
    else say "  $(basename "$d"): checksum differences (files still being written while the run is active; fine to re-run later)"; fi
  done
}
IP=""
for S in "$MAC_RESULTS/.session" "$MAC_RESULTS/.session_indep" "$MAC_RESULTS/.session_nnunet" "$MAC_RESULTS"/.session_w*; do
  [[ -f "$S" ]] || continue
  iid=$(grep '^INSTANCE_ID=' "$S" | cut -d= -f2)
  read -r st ip _ _ < <(api instance "$iid")
  [[ "$st" == active ]] && { IP=$ip; say "copying through the running instance $iid"; break; }
done
if [[ -n "$IP" ]]; then
  copy "$IP"
else
  echo "No instance is running. To read amel-filesystem a small instance must be started (billing starts), used only"
  echo "for the copy, and terminated right after."
  read -r T P < <(api cheapest)
  [[ "$T" != none ]] || { echo "no instance type with capacity in us-east-1 right now; try later"; exit 1; }
  read -r -p "Launch $T (\$$P/h) to copy the results? Type yes: " ok
  [[ "$ok" == yes ]] || { echo "cancelled (the merged reports below use what is already on the Mac)"; }
  if [[ "$ok" == yes ]]; then
    T0=$(date +%s)
    IID=$(api launch "$T" "paper2-amend-fetch"); [[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
    fin() { say "terminating the fetch instance $IID"; api terminate "$IID"
            say "fetch instance time $(( ($(date +%s) - T0) / 60 )) min, about \$$(python3 -c "print(round(($(date +%s) - $T0) / 3600 * $P, 2))")"; }
    trap fin EXIT
    for i in $(seq 1 60); do read -r s ip _ _ < <(api instance "$IID"); [[ "$s" == active && "$ip" != - ]] && { IP=$ip; break; }; sleep 15; done
    [[ -n "$IP" ]] || { say "fetch instance not active after 15 min"; exit 1; }
    for i in $(seq 1 30); do ssh $SSH_OPTS "ubuntu@$IP" true 2>/dev/null && break; sleep 10; done
    copy "$IP"
    fin; trap - EXIT                                # terminate right after the copy (not after the Mac analysis)
  fi
fi

ROOTS=("$DM"); for d in "$DH"/runs/*; do [[ -d "$d/jobs" ]] && ROOTS+=("$d"); done
if [[ ! -f "$DM/jobs/post__detinf/DONE" || ( -n "$IND_RUN" && ! -f "$DI/jobs/post__detinf/DONE" ) || -z "$IND_RUN" ]]; then
  say "copy only, no analysis: the analysis needs both deterministic passes finished (eligible-fold: $( [[ -f "$DM/jobs/post__detinf/DONE" ]] && echo done || echo not done); independent: $( [[ -n "$IND_RUN" && -f "$DI/jobs/post__detinf/DONE" ]] && echo done || echo 'not done / not launched'))"
  for f in FAILURE.md TERMINATION.txt RUN_DONE STATUS.md; do [[ -f "$DM/$f" ]] && { echo "----- $DM/$f"; head -60 "$DM/$f"; }; done
  exit 0
fi
say "Mac analysis (about 2-4 h: thresholds, radiomics on the independent masks, C, D, E, K-c, J) -> $MAC_RESULTS/FINAL"
bash "$KIT_LOCAL/mac/analyse_amend.sh" "$DM" "$MAC_RESULTS/nnunet_runs/$INDEP_RUN" "$DI"
