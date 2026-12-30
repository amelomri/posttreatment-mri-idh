"""Account / credit test (12 Dec 2026; you run it yourself, after typing yes). Not part of the final evaluation.
Launches ONE instance of the cheapest type available in ANY region, WITHOUT amel-filesystem (no data can be touched),
prints Lambda's exact answer, and terminates the instance at once (also on Ctrl-C). Cost: a few minutes of the
cheapest type (under $1). The API key is read from ~/.lambda_env and never printed.
  ~/venvs/gate12/bin/python ~/paper2_radiogenomics/lambda_final_helpers/credit_test.py
Result: LAUNCH ACCEPTED -> the account can launch (credit OK; the problem is capacity in us-east-1);
        LAUNCH REFUSED  -> Lambda's error code and message are shown (billing / account / quota / capacity)."""
import json
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path.home() / "paper2_radiogenomics/lambda_backup/mac"))
import lambda_api as L   # noqa: E402  (call(): key from ~/.lambda_env, never printed)

MAX_PRICE = 5.0           # $/h: refuse anything dearer
NAME = "paper2-credit-test"


def call(path, data=None):
    """(ok, json) without raising on HTTP errors, so Lambda's error message is shown"""
    try:
        return True, L.call(path, data)
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read())
        except Exception:
            return False, {"error": {"code": f"HTTP {e.code}", "message": str(e)}}


def status(iid):
    ok, r = call(f"/instances/{iid}")
    return (r.get("data") or {}).get("status", "unknown") if ok else "gone"


def terminate(iid):
    print(f"{time.strftime('%T')} terminating {iid}")
    for _ in range(40):                                   # up to about 10 min (booting instances may refuse at first)
        ok, r = call("/instance-operations/terminate", {"instance_ids": [iid]})
        if ok and (r.get("data") or {}).get("terminated_instances"):
            break
        print(f"  terminate not accepted yet: {json.dumps(r.get('error', r))[:200]}; retrying in 15 s")
        time.sleep(15)
    for _ in range(40):
        st = status(iid)
        if st in ("terminated", "gone"):
            print(f"{time.strftime('%T')} instance {iid}: {st} (confirmed)")
            return True
        time.sleep(15)
    print(f"WARNING: {iid} is still '{st}': terminate it in the Lambda dashboard NOW")
    return False


def main():
    ok, r = call("/instances")
    if not ok:
        sys.exit(f"Lambda API refused the instance list: {json.dumps(r)[:300]}")
    if r.get("data"):
        print("instances already on the account (test not started):")
        for d in r["data"]:
            print(" ", d["id"], d["status"], (d.get("instance_type") or {}).get("name"))
        sys.exit(1)
    ok, r = call("/instance-types")
    avail = sorted((t["instance_type"]["price_cents_per_hour"] / 100, n, reg["name"])
                   for n, t in r["data"].items() for reg in t.get("regions_with_capacity_available", []))
    if not avail:
        sys.exit("nothing available in any region right now: test not possible; try later")
    price, itype, region = avail[0]
    if price > MAX_PRICE:
        sys.exit(f"cheapest available is {itype} at ${price}/h (more than ${MAX_PRICE}): test not started")
    print(f"Test: launch {itype} in {region} (${price:.2f}/h), WITHOUT amel-filesystem, then terminate at once.")
    print("No data is touched. Cost: a few minutes (under $1).")
    if input("Type yes to launch: ").strip() != "yes":
        sys.exit("cancelled")

    print(f"{time.strftime('%T')} launching")
    ok, r = call("/instance-operations/launch", {"region_name": region, "instance_type_name": itype,
                                                 "ssh_key_names": [L.SSH_KEY_NAME], "file_system_names": [],
                                                 "quantity": 1, "name": NAME})
    ids = (r.get("data") or {}).get("instance_ids") or [] if ok else []
    if not ids:
        e = r.get("error", r)
        print("\nLAUNCH REFUSED by Lambda (nothing is running, nothing billed)")
        print(f"  code:    {e.get('code', '-') if isinstance(e, dict) else '-'}")
        print(f"  message: {e.get('message', e) if isinstance(e, dict) else e}")
        if isinstance(e, dict) and e.get("suggestion"):
            print(f"  suggestion: {e['suggestion']}")
        code = json.dumps(e).lower()
        if "capacity" in code:
            print("-> a CAPACITY refusal (the machine was taken meanwhile): this says nothing about credit; run again")
        elif any(w in code for w in ("payment", "billing", "credit", "balance", "inactive", "suspend", "account", "quota")):
            print("-> an ACCOUNT / BILLING refusal: tell the account owner and the reviewer")
        sys.exit(2)
    iid = ids[0]
    print(f"\nLAUNCH ACCEPTED: instance {iid}. The account can launch, so credit is fine;"
          f" the problem is capacity in us-east-1.")
    try:
        time.sleep(5)
    finally:
        terminate(iid)


if __name__ == "__main__":
    main()
