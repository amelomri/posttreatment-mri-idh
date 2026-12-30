"""Minimal Lambda Cloud API client of the checkpoint backup kit (copy of lambda_final/mac/lambda_api.py, with two
read-only commands added: cheapest_any, filesystems). The API key is read from ~/.lambda_env (K=...) and is never
printed. Read-only calls: instances, instance, available, cheapest, cheapest_any, filesystems. Billing calls (launch,
terminate) are made only by the scripts after the user typed yes.

  python lambda_api.py instances                      -> one line per instance: id status type ip
  python lambda_api.py instance <id>                  -> status ip type filesystems
  python lambda_api.py available <type> [<type>...]   -> first type with capacity in the region, and its $/h
  python lambda_api.py cheapest                       -> cheapest type with capacity in the region, and its $/h
  python lambda_api.py cheapest_any                   -> cheapest type of ANY kind (CPU or GPU) with capacity in the region
  python lambda_api.py filesystems                    -> one line per file system: name region in_use bytes_used
  python lambda_api.py launch <type> <name>           -> instance id
  python lambda_api.py terminate <id>
"""
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("LAMBDA_API_URL") or "https://cloud.lambdalabs.com/api/v1"   # override: rehearsal mock only
REGION = "us-east-1"
FS = "amel-filesystem"
SSH_KEY_NAME = "lambda-nopass"


def key():
    t = Path(os.environ.get("LAMBDA_ENV_FILE") or Path.home() / ".lambda_env").read_text()
    m = re.search(r"^\s*(?:export\s+)?K=['\"]?([^'\"\s]+)", t, re.M)
    if not m:
        sys.exit("~/.lambda_env must define K")
    return m.group(1)


def call(path, data=None):
    req = urllib.request.Request(API + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "User-Agent": "curl/8.7.1",   # Python-urllib's default is refused (403)
                                          "Authorization": "Basic " + base64.b64encode((key() + ":").encode()).decode()})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "instances":
        for d in call("/instances").get("data", []):
            print(d["id"], d["status"], (d.get("instance_type") or {}).get("name", "-"), d.get("ip") or "-")
    elif a[0] == "instance":
        try:
            d = call(f"/instances/{a[1]}").get("data") or {}
        except urllib.error.HTTPError as e:
            print("gone - - -" if e.code == 404 else f"error{e.code} - - -")
            return
        print(d.get("status", "unknown"), d.get("ip") or "-", (d.get("instance_type") or {}).get("name", "-"),
              ",".join(d.get("file_system_names") or []) or "-")
    elif a[0] == "filesystems":
        for f in call("/file-systems").get("data", []):
            print(f.get("name"), (f.get("region") or {}).get("name", "-"), f.get("is_in_use"), f.get("bytes_used", "-"))
    elif a[0] in ("available", "cheapest", "cheapest_any"):
        types = call("/instance-types")["data"]
        ok = {n: t["instance_type"]["price_cents_per_hour"] / 100 for n, t in types.items()
              if any(r["name"] == REGION for r in t.get("regions_with_capacity_available", []))}
        if a[0] == "available":
            for n in a[1:]:
                if n in ok:
                    print(n, ok[n])
                    return
            print("none -")
        else:
            c = ok if a[0] == "cheapest_any" else {n: p for n, p in ok.items() if n.startswith("gpu_1x_")}
            print(*(min(c.items(), key=lambda x: x[1]) if c else ("none", "-")))
    elif a[0] == "launch":
        r = call("/instance-operations/launch", {"region_name": REGION, "instance_type_name": a[1],
                                                 "ssh_key_names": [SSH_KEY_NAME], "file_system_names": [FS],
                                                 "quantity": 1, "name": a[2]})
        ids = (r.get("data") or {}).get("instance_ids") or []
        print(ids[0] if ids else "FAILED " + json.dumps(r.get("error", r))[:300])
    elif a[0] == "terminate":
        r = call("/instance-operations/terminate", {"instance_ids": [a[1]]})
        print("terminated" if (r.get("data") or {}).get("terminated_instances") else "FAILED " + json.dumps(r)[:300])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
