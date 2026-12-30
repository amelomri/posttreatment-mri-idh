#!/usr/bin/env bash
# TERMINATE (Amel runs it): refuses unless copyback_ablation.sh wrote VERIFIED_ON_MAC for this run; asks for yes.
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/terminate_ablation.sh A1
set -uo pipefail
source "$(dirname "$0")/../config.sh"
api() { "$PY_MAC" "$API_PY" "$@"; }
SF="$MAC_RESULTS/.session_$(tag_of "${1:?usage: terminate_ablation.sh A1|A2|A3|A1,A3|A1,A2,A3}")"
[[ -f "$SF" ]] || { echo "no session $SF"; exit 1; }
source "$SF"
V="$MAC_RESULTS/$CAMPAIGN/$(tag_of "$VARIANTS")/VERIFIED_ON_MAC_$RUN_ID.txt"
[[ -f "$V" ]] || { echo "no $V: run copyback_ablation.sh $VARIANTS first. Nothing terminated."; exit 1; }
cat "$V"
read -r st _ _ _ < <(api instance "$INSTANCE_ID")
case "$st" in
  active|booting|unhealthy) ;;
  *) echo "instance $INSTANCE_ID is $st: nothing to terminate"; exit 0 ;;
esac
read -r -p "Terminate instance $INSTANCE_ID ($VARIANTS, run $RUN_ID)? Type yes: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
r=$(api terminate "$INSTANCE_ID"); echo "$r"
[[ "$r" == terminated ]] && echo "STATE=terminated_by_user $(date '+%F %T')" >> "$SF"
H=$(python3 -c "import time; print(round((time.time() - $LAUNCH_EPOCH) / 3600, 2))")
echo "instance time about $H h, about \$$(python3 -c "print(round($H * $PRICE, 2))")"
