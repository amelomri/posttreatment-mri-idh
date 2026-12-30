#!/usr/bin/env bash
# EMERGENCY STOP (Amel runs it): the run stops its jobs, copies everything to amel-filesystem with checksums and writes
# READY_FOR_COPY. The instance is NOT terminated: copy back (copyback_ablation.sh), then terminate.
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/stop_ablation.sh A1
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
SF="$MAC_RESULTS/.session_$(tag_of "${1:?usage: stop_ablation.sh A1|A2|A3|A1,A3|A1,A2,A3}")"
[[ -f "$SF" ]] || { echo "no session $SF"; exit 1; }
source "$SF"
read -r st ip _ _ < <(api instance "$INSTANCE_ID")
[[ "$st" == active ]] || { echo "instance $INSTANCE_ID is $st: nothing to stop"; exit 0; }
read -r -p "Stop run $RUN_ID ($VARIANTS)? The instance is kept for the copy-back. Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
ssh $SSH_OPTS "ubuntu@$ip" "touch ~/g12/runs/$RUN_ID/STOP" \
  && echo "STOP requested. Wait for READY_FOR_COPY (status_ablation.sh $VARIANTS), then copyback_ablation.sh $VARIANTS"
