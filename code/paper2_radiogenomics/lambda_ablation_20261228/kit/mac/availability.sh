#!/usr/bin/env bash
# READ-ONLY Lambda query (no launch, no cost): single-GPU types with price and the regions with capacity now, and the
# instances on the account. The API says whether a region has capacity, not how many instances are free.
#   bash ~/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/availability.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
"$PY_MAC" -I -B - "$KIT_LOCAL/mac" <<'PY'
import sys, time
sys.path.insert(0, sys.argv[1])
import lambda_api as L
T = L.call("/instance-types")["data"]
print(time.strftime("%F %T %Z"), "- amel-filesystem is in us-east-1: only us-east-1 capacity can be used")
for n, t in sorted(T.items(), key=lambda x: x[1]["instance_type"]["price_cents_per_hour"]):
    if n.startswith("gpu_1x"):
        regs = ",".join(r["name"] for r in t.get("regions_with_capacity_available", [])) or "-"
        print(f"  {n:24s} ${t['instance_type']['price_cents_per_hour'] / 100:5.2f}/h  capacity: {regs}")
I = L.call("/instances").get("data", [])
print("instances on the account:", len(I))
for d in I:
    print("  ", d["id"][:8], d["status"], (d.get("instance_type") or {}).get("name"), d.get("name"))
PY
