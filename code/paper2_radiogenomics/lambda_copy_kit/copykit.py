#!/usr/bin/env python3
"""Paper 2: watch us-east-1 and copy ALL of amel-filesystem to this PC (portable kit; prepared 12 Dec 2026).

  python3 copykit.py dryrun   every check, shows what is available now; launches NOTHING
  python3 copykit.py run      watches us-east-1 every 2 min; when any type is available (cheapest, at most --max-price
                              $/h) it launches ONE instance with amel-filesystem and copies everything, tier by tier,
                              resumable; verifies every tier by SHA-256; terminates the instance and confirms it is gone
  python3 copykit.py status   progress (no Lambda call)
  python3 copykit.py stop     asks the running kit to stop (it terminates the instance); if the kit is not running,
                              terminates the instance of the session directly
Options: --dest <folder> (default ~/paper2_copy)  --max-price <$/h> (default 10; use 5 below 30 Mbit/s)
         --ssh-key <file> (default ~/.ssh/lambda_nopass)  --max-hours <h> (default 30)
Label tables: the two clinical label tables (UCSF-PDGM-metadata*.csv, UCSD_PTGBM-clinical-information*.xlsx) are
ALWAYS left out of the copy (--skip-label-tables is the default; copies are already on the Mac). If they are found on
amel-filesystem they are reported by name (never opened) at the top of COPY_REPORT.md and in a loud notification.

Never: more than one instance; any region but us-east-1; writing on amel-filesystem; opening, decoding or printing any
data file (files are copied as bytes by rsync and hashed as bytes by sha256sum / hashlib). The API key is asked at start
(hidden), kept in memory, and written only to the instance's own disk (600) for its self-termination guard."""
import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REGION = "us-east-1"
FS_NAME = "amel-filesystem"
SSH_KEY_NAME = "lambda-nopass"
INSTANCE_NAME = "paper2-copy"
APIS = ["https://cloud.lambdalabs.com/api/v1", "https://cloud.lambda.ai/api/v1"]
NEED_GB = 220                     # free space required before the copy (minus what is already copied)
NO_CONTACT_SEC = 3 * 3600         # instance guard: self-termination after this long without contact from the PC
MARGIN = 5e9                      # free space kept beyond each tier's remaining bytes
KIT = Path(__file__).resolve().parent
RECORDS = KIT / "records" / "records_sha256.tsv"
SSH = "ssh"
RSYNC_EXTRA = []
SCALE = 1.0                       # every wait is multiplied by SCALE (always 1 in real use)
GUARD_EVERY = 60
TEST_KEY = None

# ---- synthetic-test hooks: active ONLY when COPYKIT_API_URL points to a local fake Lambda API (never set in real use)
_T = os.environ.get("COPYKIT_API_URL")
TEST = bool(_T)
if TEST:
    if not _T.startswith("http://127.0.0.1:"):
        sys.exit("COPYKIT_API_URL is a synthetic-test hook and must point to http://127.0.0.1:<port>")
    APIS = [_T]
    SSH = os.environ.get("COPYKIT_SSH", SSH)
    NEED_GB = float(os.environ.get("COPYKIT_NEED_GB", NEED_GB))
    MARGIN = float(os.environ.get("COPYKIT_MARGIN_BYTES", MARGIN))
    RECORDS = Path(os.environ.get("COPYKIT_RECORDS", RECORDS))
    RSYNC_EXTRA = shlex.split(os.environ.get("COPYKIT_RSYNC_EXTRA", ""))
    SCALE = float(os.environ.get("COPYKIT_SCALE", "1"))
    NO_CONTACT_SEC = int(os.environ.get("COPYKIT_NO_CONTACT_SEC", NO_CONTACT_SEC))
    GUARD_EVERY = int(os.environ.get("COPYKIT_GUARD_EVERY", GUARD_EVERY))
    TEST_KEY = os.environ.get("COPYKIT_TEST_API_KEY")

LOW_DISK = 0.4 * MARGIN           # rsync failing with less than this free on the PC = disk full (2 GB in real use)
CHECK_EVERY = 120 * SCALE         # between availability checks
ENDED = ("terminated", "terminating", "gone", "unhealthy")
TIERS = {1: "frozen checkpoints (81) + nnU-Net plans/json",
         2: "other best.pt, M2 masks, code, locks, inputs, environments",
         3: "data: UCSD packages + LPS copies, ALPTDG + PDGM, masks / preprocessed inputs",
         4: "everything else (incl. last.pt, Paper 1 data)"}
STOP_SIGNALS = [signal.SIGINT, signal.SIGTERM] + ([signal.SIGHUP] if hasattr(signal, "SIGHUP") else [])


class Fatal(Exception):
    pass


class Offline(Fatal):
    """Lambda API not reachable from this PC (network)"""


class BootError(Exception):
    pass


class Stop(Exception):
    pass


class Gone(Exception):
    """the instance ended during the copy (self-termination after a long network loss, or Lambda): resume later"""


API = None


# ------------------------------------------------------------------------------------------------ logging, state
class Paths:
    def __init__(self, dest):
        self.dest = Path(dest).expanduser().resolve()
        self.data = self.dest / FS_NAME
        self.rec = self.dest / "_copy_records"
        self.state = self.rec / "state"
        self.env = self.dest / "_env_snapshot"
        self.log = self.rec / "copy.log"
        self.session = self.state / "session.json"
        self.stopf = self.state / "STOP"
        self.pidf = self.state / "run.pid"
        self.costs = self.state / "instances.json"
        self.alerts = self.state / "alerts.json"


P = None


def log(msg, console=True):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    if console:
        try:
            print(line, flush=True)
        except Exception:
            pass
    if P is not None:
        P.rec.mkdir(parents=True, exist_ok=True)
        with open(P.log, "a") as f:
            f.write(line + "\n")


def loud(msg, voice="Warning. Please read the copy kit window."):
    """banner + terminal bell (+ voice on macOS)"""
    bar = "!" * 78
    try:
        print(f"\a\n{bar}\n!! {msg}\n{bar}\a\n", flush=True)
    except Exception:
        pass
    log("LOUD WARNING: " + msg, console=False)
    if sys.platform == "darwin" and shutil.which("say") and not TEST:
        subprocess.run(["say", voice], check=False)


def alert(kind, msg):
    """kept for the top of COPY_REPORT.md, and shown loudly"""
    a = rjson(P.alerts, {})
    a[kind] = msg
    wjson(P.alerts, a)
    loud(msg)


def rjson(p, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def wjson(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    os.replace(tmp, p)


def human(b):
    return f"{b / 1e9:.2f} GB"


def stop_requested():
    return P is not None and P.stopf.exists()


def nap(seconds):
    end = time.time() + seconds
    while time.time() < end:
        if stop_requested():
            raise Stop("STOP requested (copykit.py stop)")
        time.sleep(min(2 * min(SCALE, 1), max(0, end - time.time())))


def free_bytes():
    return shutil.disk_usage(P.dest).free


def set_stop_signals(handler):
    for sg in STOP_SIGNALS:
        signal.signal(sg, handler)


# ------------------------------------------------------------------------------------------------ Lambda API
class Api:
    def __init__(self, key):
        self.key = key

    def _req(self, base, path, data):
        req = urllib.request.Request(base + path, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              "User-Agent": "curl/8.7.1",
                                              "Authorization": "Basic " + base64.b64encode((self.key + ":").encode()).decode()})
        with urllib.request.urlopen(req, timeout=60) as r:
            return 200, json.loads(r.read() or b"{}")

    def call(self, path, data=None, fallback=True):
        """(http code, json); code 0 = network error. Never raises; never prints the key."""
        last = None
        for base in (APIS if fallback else APIS[:1]):
            try:
                return self._req(base, path, data)
            except urllib.error.HTTPError as e:
                try:
                    body = json.loads(e.read() or b"{}")
                except Exception:
                    body = {}
                return e.code, body
            except Exception as e:                              # network: try the other address
                last = e
        return 0, {"error": {"code": "network", "message": str(last)[:200]}}

    def retry(self, path, tries=10):
        """read call with retries on network errors (the PC's connection may drop)"""
        for i in range(tries):
            code, r = self.call(path)
            if code != 0:
                return code, r
            log(f"  Lambda API not reachable ({r['error']['message']}); retry in {30 * SCALE:.0f} s")
            time.sleep(30 * SCALE)
        return code, r

    def instances(self):
        code, r = self.retry("/instances")
        if code == 0:
            raise Offline(f"Lambda API not reachable: {r['error']['message']}")
        if code != 200:
            raise Fatal(f"instance list refused (HTTP {code}): {json.dumps(r)[:200]}")
        return r.get("data", [])

    def instance(self, iid):
        code, r = self.retry(f"/instances/{iid}")
        if code == 404:
            return "gone", None, []
        if code != 200:
            return f"unknown(HTTP {code})", None, []
        d = r.get("data") or {}
        return d.get("status", "unknown"), d.get("ip"), d.get("file_system_names") or []

    def types(self):
        code, r = self.retry("/instance-types")
        if code == 0:
            raise Offline(f"Lambda API not reachable: {r['error']['message']}")
        if code != 200:
            raise Fatal(f"instance types refused (HTTP {code}): {json.dumps(r)[:200]}")
        return r.get("data", {})

    def launch(self, itype):
        code, r = self.call("/instance-operations/launch",
                            {"region_name": REGION, "instance_type_name": itype, "ssh_key_names": [SSH_KEY_NAME],
                             "file_system_names": [FS_NAME], "quantity": 1, "name": INSTANCE_NAME}, fallback=False)
        ids = (r.get("data") or {}).get("instance_ids") or [] if code == 200 else []
        return (ids[0] if ids else None), code, r

    def terminate(self, iid):
        code, r = self.call("/instance-operations/terminate", {"instance_ids": [iid]})
        return code == 200 and bool((r.get("data") or {}).get("terminated_instances")), code, r


def available(types, region=None):
    out = []
    for n, t in types.items():
        for reg in t.get("regions_with_capacity_available", []):
            if region is None or reg["name"] == region:
                out.append((t["instance_type"]["price_cents_per_hour"] / 100, n, reg["name"]))
    return sorted(out)


# ------------------------------------------------------------------------------------------------ local tools
def rsync_bin():
    for c in ("/opt/homebrew/bin/rsync", "/usr/local/bin/rsync", shutil.which("rsync")):
        if c and os.path.exists(c):
            out = subprocess.run([c, "--version"], capture_output=True, text=True).stdout
            m = re.search(r"version\s+(\d+)\.(\d+)", out)
            if m and (int(m.group(1)), int(m.group(2))) >= (3, 1) and "openrsync" not in out:
                return c
    return None


def is_wsl():
    try:
        return "microsoft" in Path("/proc/version").read_text().lower()
    except Exception:
        return False


def kit_check():
    bad = []
    for line in (KIT / "SHA256SUMS_kit").read_text().splitlines():
        h, f = line.split(None, 1)
        p = KIT / f.strip()
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            bad.append(f.strip())
    return bad


def du(path):
    tot = 0
    for d, _, files in os.walk(path):
        for f in files:
            try:
                tot += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return tot


class Awake:
    """keeps the PC awake while the kit runs"""

    def __init__(self):
        self.p, self.how = None, "none"
        if sys.platform == "darwin" and shutil.which("caffeinate"):
            self.p = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            self.how = "caffeinate"
        elif shutil.which("systemd-inhibit") and not is_wsl():
            self.p = subprocess.Popen(["systemd-inhibit", "--what=sleep:idle", "--who=paper2-copy",
                                       "--why=copying amel-filesystem", "--mode=block", "sleep", "infinity"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(2)
            self.how = "systemd-inhibit" if self.p.poll() is None else "none (systemd-inhibit refused)"
        if is_wsl():
            self.how = "WSL: Windows sleep must be set to Never (README step W4)"

    def close(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()


# ------------------------------------------------------------------------------------------------ preflight
def preflight(args):
    global P
    P = Paths(args.dest)
    P.state.mkdir(parents=True, exist_ok=True)
    ok = True

    def res(good, msg):
        nonlocal ok
        print(f"  [{'OK' if good else 'FAIL'}] {msg}", flush=True)
        ok = ok and good

    print("Checks on this PC:" + ("   (SYNTHETIC TEST MODE: fake Lambda API on 127.0.0.1)" if TEST else ""))
    bad = kit_check()
    res(not bad, "kit files match SHA256SUMS_kit" + (f" (differ: {bad[:3]})" if bad else ""))
    res(sys.version_info >= (3, 8), f"Python {sys.version.split()[0]} (3.8 or newer)")
    rs = rsync_bin()
    res(bool(rs), f"rsync 3.1 or newer: {rs or 'NOT FOUND (see README: install rsync)'}")
    res(bool(shutil.which(SSH)) and bool(shutil.which("ssh-keygen")), "ssh and ssh-keygen installed")
    key = Path(args.ssh_key).expanduser()
    pub = None
    if not key.exists():
        res(False, f"SSH key {key} not found (copy it by USB; README step 2)")
    else:
        mode = key.stat().st_mode & 0o777
        res(mode in (0o600, 0o400), f"SSH key {key} permissions {oct(mode)} (must be 600: chmod 600 {key})")
        r = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(key)], capture_output=True, text=True)
        pub = r.stdout.split()[1] if r.returncode == 0 and len(r.stdout.split()) > 1 else None
        res(bool(pub), "SSH key readable without a passphrase")
    already = du(P.data) if P.data.exists() else 0
    free = free_bytes()
    need = max(NEED_GB * 1e9 - already, min(10e9, NEED_GB * 1e9))
    res(free >= need, f"free space at {P.dest}: {human(free)} (need {human(need)}: {NEED_GB:g} GB minus {human(already)} already copied)")
    aw = "caffeinate" if sys.platform == "darwin" else ("WSL (set Windows sleep to Never)" if is_wsl()
                                                        else ("systemd-inhibit" if shutil.which("systemd-inhibit") else "none found"))
    print(f"  [INFO] keep-awake: {aw}")
    print("  [INFO] label tables: always left out of the copy; reported by name (never opened) if found")
    if not ok:
        print("\nPREFLIGHT FAILED (see FAIL lines above). Nothing launched; Lambda was not contacted.")
        sys.exit(1)

    api_key = TEST_KEY if TEST and TEST_KEY else getpass.getpass("\nLambda API key (hidden; not saved on this PC): ").strip()
    api = Api(api_key)
    print("Checks with Lambda (read-only):")
    code, r = api.retry("/instances", tries=3)
    res(code == 200, f"API key accepted (HTTP {code})")
    if code != 200:
        print("\nPREFLIGHT FAILED: the API key was refused or Lambda is not reachable. Nothing launched.")
        sys.exit(1)
    insts = r.get("data", [])
    code, r = api.retry("/ssh-keys", tries=3)
    keys = {k.get("name"): (k.get("public_key") or "").split() for k in r.get("data", [])} if code == 200 else {}
    acc = keys.get(SSH_KEY_NAME)
    res(bool(acc), f"SSH key '{SSH_KEY_NAME}' registered on the Lambda account")
    if acc and pub:
        res(len(acc) > 1 and acc[1] == pub, f"the local SSH key file is the private key of '{SSH_KEY_NAME}'")
    code, r = api.retry("/file-systems", tries=3)
    fs = [f for f in r.get("data", []) if f.get("name") == FS_NAME] if code == 200 else []
    good = bool(fs) and (fs[0].get("region") or {}).get("name") == REGION
    used = fs[0].get("bytes_used") if fs else None
    res(good, f"file system {FS_NAME} exists in {REGION}" + (f" ({used / 1e9:.1f} GB used)" if used else ""))
    print(f"  [INFO] instances on the account now: {len(insts)}"
          + "".join(f"\n         {i.get('name')} {i['id']} {i['status']} {(i.get('instance_type') or {}).get('name')}"
                    for i in insts))
    types = api.types()
    av = available(types)
    print(f"\nAvailable now (Lambda lists {len(types)} types):")
    regs = {}
    for p, n, reg in av:
        regs.setdefault(reg, []).append(f"{n} ${p:.2f}/h")
    for reg in sorted(regs):
        print(f"  {reg:16s} {', '.join(regs[reg])}")
    ue = [x for x in av if x[2] == REGION]
    print(f"  -> {REGION}: " + (", ".join(f"{n} ${p:.2f}/h" for p, n, _ in ue) if ue else "NOTHING available")
          + f"   (the kit would launch the cheapest at most ${args.max_price:g}/h)")
    print("\nLocal progress:")
    for n in (1, 2, 3, 4):
        v = rjson(P.state / f"tier{n}.verified")
        print(f"  tier {n} ({TIERS[n]}): " + (f"VERIFIED ({v['files']} files, {human(v['bytes'])})" if v else "not done"))
    if not ok:
        print("\nPREFLIGHT FAILED (see FAIL lines above). Nothing launched.")
        sys.exit(1)
    return api, rs


# ------------------------------------------------------------------------------------------------ SSH helpers
class Remote:
    def __init__(self, ip, iid, key):
        self.ip, self.iid = ip, iid
        kh = P.state / f"known_hosts_{iid}"
        self.opts = ["-i", str(Path(key).expanduser()), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                     "-o", "ConnectTimeout=30", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=10",
                     "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={kh}"]
        self.e = " ".join(shlex.quote(o) for o in [SSH] + self.opts)

    def run(self, cmd, input=None, timeout=None, check_conn=True):
        """(rc, stdout bytes); retries connection failures (rc 255) for up to about 30 min; raises Gone if Lambda
        reports the instance ended meanwhile"""
        for t in range(60):
            try:
                p = subprocess.run([SSH] + self.opts + [f"ubuntu@{self.ip}", cmd], input=input,
                                   capture_output=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                return 124, b""
            if p.returncode != 255 or not check_conn:
                return p.returncode, p.stdout
            st = API.instance(self.iid)[0] if API else "active"
            if st in ENDED:
                raise Gone(f"instance {self.iid} is {st}")
            log(f"  SSH connection failed (attempt {t + 1}; instance {st}); retry in {30 * SCALE:.0f} s")
            nap(30 * SCALE)
        return 255, b""

    def put(self, data, remote_path, mode="644"):
        rc, _ = self.run(f"umask 077; cat > {remote_path}.tmp && chmod {mode} {remote_path}.tmp && mv {remote_path}.tmp {remote_path}",
                         input=data)
        if rc != 0:
            raise Fatal(f"upload of {remote_path} failed (rc {rc})")

    def get(self, remote_path):
        rc, out = self.run(f"cat {remote_path}")
        if rc != 0:
            raise Fatal(f"download of {remote_path} failed (rc {rc})")
        return out


# ------------------------------------------------------------------------------------------------ termination
def terminate_confirm(api, iid):
    """terminate and re-terminate until Lambda no longer lists the instance; warn loudly while it is not gone.
    'terminating' counts as NOT gone."""
    def wait_msg(*a):
        try:
            print("\n  (terminating the instance: please wait for the confirmation)", flush=True)
        except Exception:
            pass
    set_stop_signals(wait_msg)
    if P is not None:
        P.stopf.unlink(missing_ok=True)                       # the stop request is being carried out
    log(f"terminating instance {iid}")
    t0, last, warned = time.time(), 0, 0
    while True:
        if time.time() - last > 300 * SCALE:
            ok, code, r = api.terminate(iid)
            log(f"  terminate request: {'accepted' if ok else f'HTTP {code} {json.dumps(r)[:150]}'}")
            last = time.time()
        st, _, _ = api.instance(iid)
        try:
            listed = [i for i in api.instances() if i["id"] == iid and i.get("status") != "terminated"]
        except Fatal:
            listed = [iid]
        if st in ("terminated", "gone") and not listed:
            log(f"instance {iid} is gone (status {st}; not in the instance list): CONFIRMED")
            return True
        secs = time.time() - t0
        log(f"  instance {iid}: {st} after {secs:.0f} s (not gone yet)")
        if secs > 15 * 60 * SCALE and time.time() - warned > 300 * SCALE:
            loud(f"instance {iid} is still '{st}' {secs / 60:.0f} min after the terminate request. The kit keeps "
                 f"re-terminating; if this lasts, ask the account owner to terminate it in the Lambda dashboard.",
                 voice="Warning. Lambda instance not terminated.")
            warned = time.time()
        time.sleep(30 * SCALE)


def close_cost(iid):
    costs = rjson(P.costs, [])
    for c in costs:
        if c["instance_id"] == iid and not c.get("end_epoch"):
            c["end_epoch"] = int(time.time())
    wjson(P.costs, costs)


def end_instance(api, s):
    terminate_confirm(api, s["instance_id"])
    close_cost(s["instance_id"])
    P.session.unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------ watch and launch
def watch_and_launch(api, args):
    """returns a session dict (one instance of ours, launched or adopted)"""
    n = 0
    while True:
        if stop_requested():
            raise Stop("STOP requested")
        try:
            insts = api.instances()
            ours = [i for i in insts if i.get("name") == INSTANCE_NAME and i.get("status") not in ("terminated", "terminating")]
            if ours:
                i = ours[0]
                log(f"adopting the kit's running instance {i['id']} ({i['status']})")
                s = {"instance_id": i["id"], "type": (i.get("instance_type") or {}).get("name"),
                     "price": ((i.get("instance_type") or {}).get("price_cents_per_hour") or 0) / 100,
                     "launch_epoch": int(time.time())}
                costs = rjson(P.costs, [])
                prev = [c for c in costs if c["instance_id"] == i["id"]]
                if prev:
                    s["launch_epoch"] = prev[0]["launch_epoch"]        # keeps the original time limit
                else:
                    costs.append(dict(s, end_epoch=None))
                    wjson(P.costs, costs)
                wjson(P.session, s)
                return s
            if insts:
                log(f"{len(insts)} other instance(s) on the account ({', '.join(i.get('name') or i['id'] for i in insts)}): "
                    f"NOT launching (never more than one instance); checking again in {CHECK_EVERY / 60:g} min")
                nap(CHECK_EVERY)
                continue
            cands = [(p, t) for p, t, _ in available(api.types(), REGION) if p <= args.max_price]
        except Offline as e:
            log(f"{e}: still watching (next check in {CHECK_EVERY / 60:g} min)")
            nap(CHECK_EVERY)
            continue
        n += 1
        if not cands:
            if n == 1 or n % 15 == 0:
                log(f"watching {REGION}: nothing available at most ${args.max_price:g}/h (check {n}; every {CHECK_EVERY / 60:g} min)")
            else:
                try:
                    print(f"{time.strftime('%H:%M:%S')} {REGION}: nothing available (check {n})", flush=True)
                except Exception:
                    pass
            nap(CHECK_EVERY)
            continue
        for price, itype in cands:
            log(f"{REGION}: {itype} available at ${price:.2f}/h: launching ONE instance with {FS_NAME}")
            iid, code, r = api.launch(itype)
            if not iid and code == 0:                                  # network error: did it launch anyway?
                time.sleep(30 * SCALE)
                try:
                    mine = [i for i in api.instances() if i.get("name") == INSTANCE_NAME]
                except Offline:
                    mine = []
                iid = mine[0]["id"] if mine else None
            if iid:
                s = {"instance_id": iid, "type": itype, "price": price, "launch_epoch": int(time.time())}
                wjson(P.session, s)
                costs = rjson(P.costs, [])
                costs.append(dict(s, end_epoch=None))
                wjson(P.costs, costs)
                log(f"LAUNCHED {iid} ({itype}, ${price:.2f}/h). Billing has started.")
                return s
            log(f"  launch refused (HTTP {code}): {json.dumps(r.get('error', r))[:200]}")
        nap(CHECK_EVERY)


# ------------------------------------------------------------------------------------------------ copy
def parse_sha_list(data):
    """sha256sum output -> {path: sha}"""
    out = {}
    for raw in data.decode("utf-8", "surrogateescape").split("\n"):
        if not raw:
            continue
        esc = raw.startswith("\\")
        line = raw[1:] if esc else raw
        h, name = line[:64], line[66:]
        if esc:
            name = name.replace("\\n", "\n").replace("\\\\", "\\")
        out[name] = h
    return out


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(4 << 20), b""):
            h.update(b)
    return h.hexdigest()


def local_hashes(paths):
    def one(rel):
        p = P.data / rel
        try:
            return rel, sha_file(p) if p.is_file() and not p.is_symlink() else "missing"
        except OSError:
            return rel, "missing"
    out, last = {}, time.time()
    with ThreadPoolExecutor(4) as ex:
        for rel, h in ex.map(one, paths):
            out[rel] = h
            if time.time() - last > 60:
                log(f"  hashing on this PC: {len(out)} of {len(paths)} files")
                last = time.time()
    return out


def run_rsync(rs, remote, listfile, deadline, extra=()):
    tmpd = P.rec / "rsync_tmp"           # rsync's temporary files: outside the copy, same disk (a hard kill leaves them here)
    cmd = [rs, "-a", "--partial", "--partial-dir=.rsync-partial", f"--temp-dir={tmpd}", "--from0",
           f"--files-from={listfile}", "--timeout=600", "--info=progress2", *RSYNC_EXTRA, *extra, "-e", remote.e,
           f"ubuntu@{remote.ip}:{FS_NAME}/", str(P.data) + "/"]
    wait = 30 * SCALE
    for attempt in range(1, 1000):
        if time.time() > deadline:
            raise Fatal("time limit reached")
        P.data.mkdir(parents=True, exist_ok=True)
        tmpd.mkdir(parents=True, exist_ok=True)
        for f in tmpd.iterdir():                                # leftovers of an rsync killed hard; never part of the copy
            if f.is_file() and not f.is_symlink():
                f.unlink()
        p = subprocess.Popen(cmd)
        try:
            while p.poll() is None:
                if stop_requested():
                    raise Stop("STOP requested (copykit.py stop)")
                if time.time() > deadline:
                    raise Fatal("time limit reached")
                time.sleep(min(5, max(0.2, 5 * SCALE)))
        finally:
            if p.poll() is None:                                # never leave rsync running behind the kit
                p.terminate()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
        rc = p.returncode
        if rc == 0:
            return
        if rc == 11 or free_bytes() < LOW_DISK:
            raise Fatal(f"rsync rc {rc}: disk full or write error on this PC ({human(free_bytes())} free)")
        st = API.instance(remote.iid)[0] if API else "active"
        if st in ENDED:
            raise Gone(f"instance {remote.iid} is {st}")
        if rc in (23, 24) and attempt >= 3:
            log(f"  rsync rc {rc} (some files could not be transferred) after {attempt} attempts: continuing; "
                f"they will show as missing in the check")
            return
        log(f"  rsync stopped (rc {rc}; instance {st}; network?); attempt {attempt + 1} in {wait:.0f} s "
            f"(resumes where it stopped)")
        nap(wait)
        wait = min(wait * 2, 300 * SCALE)


def copy_tier(n, rs, remote, deadline, records):
    S = P.state
    info = rjson(S / "tiers.json")[str(n)]
    if (S / f"tier{n}.verified").exists():
        log(f"tier {n}: already verified; skipped")
        return
    log(f"===== tier {n}: {TIERS[n]}: {info['files']} files + {info['links']} links, {human(info['bytes'])}")
    if info["entries"] == 0:
        wjson(S / f"tier{n}.verified", {"files": 0, "links": 0, "bytes": 0, "ok": 0, "bad": 0, "not_hashed": 0,
                                        "time": time.strftime("%F %T")})
        return
    regs = [x for x in (S / f"tier{n}.reg").read_bytes().decode("utf-8", "surrogateescape").split("\0") if x]
    have = 0
    for r in regs:
        p = P.data / r
        if p.is_file() and not p.is_symlink():
            have += p.stat().st_size
    remaining = max(0, info["bytes"] - have)
    if free_bytes() < remaining + MARGIN:
        raise Fatal(f"not enough disk space for tier {n}: {human(free_bytes())} free, {human(remaining)} still to "
                    f"copy + {human(MARGIN)} margin")
    # remote hashing (detached on the instance, in parallel with the copy)
    remote.run(f"cd ~/copy && if [ ! -f tier{n}.sha.rc ] && ! {{ [ -f tier{n}.sha.pid ] && kill -0 \"$(cat tier{n}.sha.pid)\" "
               f"2>/dev/null; }}; then setsid nohup bash ~/copy/remote_hash.sh {n} > /dev/null 2>&1 < /dev/null & fi")
    t0 = time.time()
    run_rsync(rs, remote, S / f"tier{n}.all", deadline)
    log(f"tier {n}: copy finished in {(time.time() - t0) / 60:.1f} min; waiting for the hashes from the instance")
    while True:
        rc, out = remote.run(f"cat ~/copy/tier{n}.sha.rc 2>/dev/null")
        if rc == 0 and out.strip():
            break
        if time.time() > deadline:
            raise Fatal("time limit reached")
        nap(30 * SCALE)
    hrc = out.decode().strip()
    raw = remote.get(f"~/copy/tier{n}.sha.tmp")
    (S / f"tier{n}.remote.sha256").write_bytes(raw)
    rsha = parse_sha_list(raw)
    if hrc != "0":
        log(f"  hashing on the instance ended with rc {hrc} (some files unreadable there): {len(rsha)} of {len(regs)} hashed")
    log(f"tier {n}: checking {len(regs)} files on this PC against the instance's SHA-256")
    loc = local_hashes(regs)
    for rnd in (1, 2):                                       # re-copy what is missing or different, twice at most
        bad = [r for r in regs if r in rsha and loc.get(r) != rsha[r]]
        if not bad:
            break
        log(f"  {len(bad)} files missing or different: copying them again (round {rnd}, with checksums): "
            + ", ".join(bad[:3]) + (" ..." if len(bad) > 3 else ""))
        lst = S / f"tier{n}.redo"
        lst.write_bytes(b"".join(r.encode("utf-8", "surrogateescape") + b"\0" for r in bad))
        run_rsync(rs, remote, lst, deadline, extra=("--checksum",))
        loc.update(local_hashes(bad))
    okset = {r for r in regs if r in rsha and loc.get(r) == rsha[r]}
    bad = [r for r in regs if r in rsha and loc.get(r) != rsha[r]]
    unh = [r for r in regs if r not in rsha]
    with open(P.rec / f"VERIFY_tier{n}.tsv", "w") as f:
        f.write("path\tsha256_instance\tsha256_pc\tresult\n")
        for r in regs:
            res = "ok" if r in okset else ("NOT HASHED ON INSTANCE" if r not in rsha else "DIFFERENT OR MISSING")
            f.write(f"{r}\t{rsha.get(r, '-')}\t{loc.get(r, '-')}\t{res}\n")
    rc_ = {"frozen": [0, 0], "run": [0, 0]}
    rec_bad = []
    with open(P.rec / f"RECORDS_tier{n}.tsv", "w") as f:
        f.write("path\tsha256_record\tsha256_pc\tresult\tsource\n")
        for r in regs:
            for h, src, cls in records.get(r, []):
                same = loc.get(r) == h
                rc_[cls][0 if same else 1] += 1
                if not same and cls == "frozen":
                    rec_bad.append(r)
                f.write(f"{r}\t{h}\t{loc.get(r, '-')}\t{'match' if same else 'DIFFERS'}\t{src}\n")
    if n == 1 and (bad or unh):
        lst = bad + unh
        alert("tier1_mismatch", f"TIER 1 (frozen checkpoints): {len(bad)} file(s) still DIFFERENT or MISSING on this PC "
              f"after the re-copies, {len(unh)} not hashable on the instance: " + ", ".join(lst[:5])
              + (" ..." if len(lst) > 5 else "") + " (see VERIFY_tier1.tsv)")
    if n == 1 and rec_bad:
        alert("tier1_records", f"TIER 1 (frozen checkpoints): {len(rec_bad)} file(s) differ from the FROZEN SHA-256 "
              f"records: " + ", ".join(rec_bad[:5]) + (" ..." if len(rec_bad) > 5 else "") + " (see RECORDS_tier1.tsv)")
    v = {"files": len(regs), "links": info["links"], "bytes": info["bytes"], "ok": len(okset), "bad": len(bad),
         "not_hashed": len(unh), "records_frozen_match": rc_["frozen"][0], "records_frozen_differ": rc_["frozen"][1],
         "records_run_match": rc_["run"][0], "records_run_differ": rc_["run"][1], "time": time.strftime("%F %T")}
    wjson(S / f"tier{n}.verified", v)
    log(f"tier {n}: VERIFIED {len(okset)} of {len(regs)} files identical to amel-filesystem"
        f" ({len(bad)} different/missing, {len(unh)} not hashable there); run records: frozen {rc_['frozen'][0]} match /"
        f" {rc_['frozen'][1]} differ, run {rc_['run'][0]} match / {rc_['run'][1]} differ")


def load_records():
    rec = {}
    for line in RECORDS.read_text().splitlines()[1:]:
        p, h, src, cls = line.split("\t")
        rec.setdefault(p, []).append((h, src, cls))
    return rec


def session_copy(api, args, rs, s):
    """the whole copy on one instance; returns True when all tiers are verified"""
    iid = s["instance_id"]
    deadline = s["launch_epoch"] + args.max_hours * 3600
    log(f"waiting until {iid} is active (usually 2-10 min)")
    t0 = time.time()
    while True:
        st, ip, fs = api.instance(iid)
        if st == "active" and ip:
            break
        if st in ENDED:
            raise BootError(f"instance {st} while booting")
        if time.time() - t0 > 20 * 60 * SCALE:
            raise BootError("not active after 20 min")
        if time.time() > deadline:
            raise Fatal("time limit reached")
        nap(15 * SCALE)
    if FS_NAME not in fs:
        raise Fatal(f"{FS_NAME} is not attached to {iid}")
    s["ip"] = ip
    wjson(P.session, s)
    remote = Remote(ip, iid, args.ssh_key)
    good, t0 = 0, time.time()
    while good < 3:
        rc, _ = remote.run("true", timeout=60, check_conn=False)
        good = good + 1 if rc == 0 else 0
        if time.time() - t0 > 15 * 60 * SCALE:
            raise BootError("SSH not reachable after 15 min")
        nap((5 if rc == 0 else 15) * SCALE)
    log(f"SSH ready ({ip})")
    rc, _ = remote.run(f"mkdir -p ~/copy && test -d ~/{FS_NAME}/paper2")
    if rc != 0:
        raise Fatal(f"~/{FS_NAME}/paper2 not found on the instance")
    rc, _ = remote.run("command -v rsync >/dev/null || (sudo apt-get update -qq && sudo apt-get install -y -qq rsync) >/dev/null 2>&1; "
                       "command -v rsync >/dev/null && command -v sha256sum >/dev/null && command -v python3 >/dev/null")
    if rc != 0:
        raise Fatal("rsync, sha256sum or python3 missing on the instance")
    for f in ("remote_tiers.py", "remote_guard.sh", "remote_env.sh", "remote_hash.sh"):
        remote.put((KIT / "kit" / f).read_bytes(), f"~/copy/{f}")
    remote.put((KIT / "records" / "manifest_81.tsv").read_bytes(), "~/copy/manifest_81.tsv")
    remote.put(f"K={api.key}\n".encode(), "~/.lambda_env", mode="600")
    remote.run("touch ~/copy/ALIVE")
    remote.run(f"cd ~/copy && if ! {{ [ -f guard.pid ] && kill -0 \"$(cat guard.pid)\" 2>/dev/null; }}; then "
               f"INSTANCE_ID={iid} LAUNCH_EPOCH={s['launch_epoch']} MAX_SEC={int(args.max_hours * 3600 + 900 * SCALE)} "
               f"NO_CONTACT_SEC={NO_CONTACT_SEC} GUARD_EVERY={GUARD_EVERY} "
               f"setsid nohup bash ~/copy/remote_guard.sh ~/copy >> ~/copy/guard.log 2>&1 < /dev/null & fi")
    rc, _ = remote.run('sleep 2; kill -0 "$(cat ~/copy/guard.pid)" 2>/dev/null')
    if rc != 0:
        raise Fatal("the self-termination guard did not start on the instance")
    log(f"guard running on the instance (self-termination after {NO_CONTACT_SEC / 3600:g} h without contact from this PC, "
        f"or {args.max_hours:g} h + {15 * SCALE:g} min after the launch)")
    alive = threading.Event()

    def keepalive():
        while not alive.wait(300 * SCALE):
            try:
                remote.run("touch ~/copy/ALIVE", timeout=60, check_conn=False)
            except Exception:
                pass
    threading.Thread(target=keepalive, daemon=True).start()
    try:
        log("listing amel-filesystem into tiers (names and sizes only; a few minutes)")
        rc, out = remote.run(f"python3 ~/copy/remote_tiers.py ~/{FS_NAME} ~/copy/manifest_81.tsv ~/copy skip-labels")
        if rc != 0:
            raise Fatal(f"tier listing failed on the instance (rc {rc})")
        T = json.loads(remote.get("~/copy/tiers.json"))
        wjson(P.state / "tiers.json", T)
        for n in (1, 2, 3, 4):
            (P.state / f"tier{n}.all").write_bytes(remote.get(f"~/copy/tier{n}.all"))
            (P.state / f"tier{n}.reg").write_bytes(remote.get(f"~/copy/tier{n}.reg"))
            log(f"  tier {n}: {T[str(n)]['files']} files, {T[str(n)]['links']} links, {human(T[str(n)]['bytes'])}")
        lt = T.get("label_tables_found", [])
        if lt:
            alert("label_tables", f"LABEL TABLES FOUND ON amel-filesystem: " + ", ".join(x[0] for x in lt)
                  + ". Pre-existing finding: labels were on Lambda before the final evaluation (to be recorded in "
                    "DECISIONS_LOG). Not opened; left out of the copy.")
        else:
            log("label tables on amel-filesystem (names only): none found")
        if T["missing_frozen_checkpoints"]:
            alert("missing_checkpoints", f"{len(T['missing_frozen_checkpoints'])} of the 81 frozen checkpoints are NOT "
                  f"on amel-filesystem: {T['missing_frozen_checkpoints'][:3]} (see state/tiers.json)")
        records = load_records()
        for n in (1, 2, 3, 4):
            copy_tier(n, rs, remote, deadline, records)
            if n == 2 and not list(P.env.glob("env_snapshot_*.txt")):
                rc, out = remote.run("bash ~/copy/remote_env.sh", timeout=1800)
                P.env.mkdir(parents=True, exist_ok=True)
                (P.env / f"env_snapshot_{iid}.txt").write_bytes(out)
                log(f"environment snapshot saved ({P.env.name}/env_snapshot_{iid}.txt)")
        remote.run("touch ~/copy/DONE")
        return True
    finally:
        alive.set()


def report(finished, note=""):
    costs = rjson(P.costs, [])
    lines = [f"# Copy of amel-filesystem: {'COMPLETE' if finished else 'INCOMPLETE (re-run to resume)'}", ""]
    alerts = rjson(P.alerts, {})
    if alerts:
        lines += ["## ALERTS (send this report to the investigator)", ""]
        for k in ("tier1_mismatch", "tier1_records", "missing_checkpoints", "label_tables"):
            if k in alerts:
                lines.append(f"- **{alerts[k]}**")
        lines.append("")
    lines.append(f"- Written {time.strftime('%F %T %Z')}; destination {P.data}")
    if note:
        lines.append(f"- {note}")
    tot_h = tot_c = 0.0
    for c in costs:
        end = c.get("end_epoch") or time.time()
        h = (end - c["launch_epoch"]) / 3600
        tot_h += h
        tot_c += h * c["price"]
        lines.append(f"- Instance {c['instance_id']} ({c['type']}, ${c['price']:.2f}/h, {REGION}, {FS_NAME}): "
                     f"{time.strftime('%F %T', time.localtime(c['launch_epoch']))}, about {h:.2f} h, about ${h * c['price']:.2f}")
    lines += [f"- Total: about {tot_h:.2f} instance hours, about ${tot_c:.2f} (instance hours only; data-transfer "
              f"charges not checked)", "",
              "| tier | content | files | links | size | identical to amel-filesystem (SHA-256) | frozen records match / differ | run records match / differ |",
              "|---|---|---|---|---|---|---|---|"]
    for n in (1, 2, 3, 4):
        v = rjson(P.state / f"tier{n}.verified")
        if v:
            extra = (f" ({v['bad']} differ/missing, {v.get('not_hashed', 0)} not hashable)"
                     if v['bad'] or v.get('not_hashed') else "")
            lines.append(f"| {n} | {TIERS[n]} | {v['files']} | {v.get('links', 0)} | {human(v['bytes'])} | "
                         f"{v['ok']} of {v['files']}{extra} | {v.get('records_frozen_match', 0)} / "
                         f"{v.get('records_frozen_differ', 0)} | {v.get('records_run_match', 0)} / {v.get('records_run_differ', 0)} |")
        else:
            lines.append(f"| {n} | {TIERS[n]} | not done | | | | | |")
    T = rjson(P.state / "tiers.json", {})
    if T:
        lines.append(f"\n- Frozen checkpoints missing on amel-filesystem: {len(T.get('missing_frozen_checkpoints', []))}")
        lt = T.get("label_tables_found", [])
        lines.append(f"- Label tables found on amel-filesystem (names only, never opened): {len(lt)}"
                     + (f" (left out of the copy: " + ", ".join(x[0] for x in lt) + ")" if lt else ""))
    lines += ["- Files were copied byte for byte (rsync) and hashed byte for byte (sha256sum on the instance, Python",
              "  hashlib on this PC). No data file was opened, decoded or printed. Nothing was written on amel-filesystem.",
              "- Details: VERIFY_tier<N>.tsv (instance vs PC), RECORDS_tier<N>.tsv (PC vs run records), copy.log."]
    (P.rec / "COPY_REPORT.md").write_text("\n".join(lines) + "\n")
    return P.rec / "COPY_REPORT.md"


# ------------------------------------------------------------------------------------------------ commands
def running_pid():
    if P.pidf.exists():
        try:
            pid = int(P.pidf.read_text())
            os.kill(pid, 0)
            return pid
        except (OSError, ValueError):
            pass
    return None


def cmd_run(args):
    global API
    api, rs = preflight(args)
    API = api
    if running_pid():
        sys.exit(f"the kit is already running (pid {running_pid()}): use 'status' or 'stop'")
    print(f"""
REAL RUN. From now on the kit:
  - checks {REGION} every {CHECK_EVERY / 60:g} min; as soon as ANY type is available at most ${args.max_price:g}/h, it LAUNCHES
    one instance with {FS_NAME} WITHOUT asking again (billing starts; never more than one; never another region);
  - copies all of {FS_NAME} (about 189 GB; label tables left out) to {P.data}, tier by tier, and checks every file
    by SHA-256;
  - terminates the instance when done, on any error, on Ctrl-C / 'stop', or after {args.max_hours:g} h at most, and
    checks until Lambda no longer lists it. Worst case cost: {args.max_hours:g} h x ${args.max_price:g}/h = ${args.max_hours * args.max_price:.0f}
    (instance hours; data-transfer charges not checked).
Keep this PC on, plugged in and connected. Ctrl-C stops safely (the instance is terminated). Re-run to resume.""")
    if input("Type yes to start watching: ").strip() != "yes":
        sys.exit("cancelled")
    P.stopf.unlink(missing_ok=True)
    P.pidf.write_text(str(os.getpid()))
    awake = Awake()
    log(f"===== run started (keep-awake: {awake.how}; max ${args.max_price:g}/h; max {args.max_hours:g} h; "
        f"label tables left out)")

    def on_signal(signum, frame):
        raise Stop(f"signal {signum}")
    set_stop_signals(on_signal)
    boots = 0
    try:
        while True:
            s = rjson(P.session)
            if s:
                st, _, _ = api.instance(s["instance_id"])
                if st in ("terminated", "gone"):
                    log(f"previous instance {s['instance_id']} is {st}")
                    close_cost(s["instance_id"])
                    P.session.unlink(missing_ok=True)
                    s = None
                elif st in ENDED:
                    log(f"previous instance {s['instance_id']} is {st}: making sure it is gone")
                    end_instance(api, s)
                    set_stop_signals(on_signal)
                    s = None
                else:
                    log(f"resuming with instance {s['instance_id']} ({st})")
            if not s:
                s = watch_and_launch(api, args)
            try:
                done = session_copy(api, args, rs, s)
            except Gone as e:
                log(f"{e}: the copy stopped; files copied so far are kept")
                end_instance(api, s)
                set_stop_signals(on_signal)
                log("back to watching; the copy resumes on the next instance")
                continue
            except BootError as e:
                boots += 1
                log(f"instance failed to start: {e}")
                end_instance(api, s)
                set_stop_signals(on_signal)
                if boots >= 3:
                    raise Fatal("three instances failed to start")
                log("back to watching")
                continue
            report(done)
            end_instance(api, s)
            rp = report(done, note=f"instance {s['instance_id']} terminated and confirmed gone")
            print("\n" + rp.read_text())
            if rjson(P.alerts):
                loud("The report has ALERTS at the top: send it to the investigator.")
            log(f"COMPLETE. Report: {rp}")
            return 0
    except Exception as e:                                       # Stop, Fatal, or anything unexpected
        set_stop_signals(lambda *a: None)
        kind = "stopped" if isinstance(e, Stop) else "ERROR"
        log(f"{kind}: {type(e).__name__}: {e}")
        s = rjson(P.session)
        if s:
            end_instance(api, s)
            rp = report(False, note=f"{kind}: {e}; instance {s['instance_id']} terminated and confirmed gone")
        else:
            rp = report(False, note=f"{kind}: {e}; no instance was running")
        try:
            print("\n" + rp.read_text())
        except Exception:
            pass
        if rjson(P.alerts):
            loud("The report has ALERTS at the top: send it to the investigator.")
        log(f"{kind.upper()}. Report: {rp}. Re-run the same command to resume.")
        return 1 if isinstance(e, Stop) else 2
    finally:
        awake.close()
        P.pidf.unlink(missing_ok=True)
        P.stopf.unlink(missing_ok=True)


def cmd_dryrun(args):
    preflight(args)
    print("\nDRY RUN finished: every check done, nothing launched.")


def cmd_status(args):
    global P
    P = Paths(args.dest)
    s = rjson(P.session)
    print(f"kit running on this PC: {'yes' if running_pid() else 'no'}")
    print("instance: " + (f"{s['instance_id']} ({s.get('type')}, ${s.get('price')}/h, launched "
                          f"{time.strftime('%F %T', time.localtime(s['launch_epoch']))})" if s else "none"))
    for n in (1, 2, 3, 4):
        v = rjson(P.state / f"tier{n}.verified")
        print(f"tier {n} ({TIERS[n]}): " + (f"VERIFIED {v['ok']} of {v['files']} files, {human(v['bytes'])}" if v else "not done"))
    print(f"copied so far: {human(du(P.data)) if P.data.exists() else '0'}")
    for v in (rjson(P.alerts, {}) or {}).values():
        print(f"ALERT: {v}")
    if P.log.exists():
        print("\nlast log lines:")
        print("\n".join(P.log.read_text().splitlines()[-15:]))


def cmd_stop(args):
    global P
    P = Paths(args.dest)
    if running_pid():
        P.stopf.write_text(time.strftime("%F %T"))
        print("STOP requested: the running kit stops within seconds, terminates the instance and confirms it is gone.")
        print("Watch its terminal (or: python3 copykit.py status).")
        return
    s = rjson(P.session)
    if not s:
        print("the kit is not running and no instance is recorded: nothing to stop")
        return
    key = TEST_KEY if TEST and TEST_KEY else getpass.getpass("Lambda API key (hidden): ").strip()
    if input(f"Terminate instance {s['instance_id']}? Type yes: ").strip() == "yes":
        end_instance(Api(key), s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["dryrun", "run", "status", "stop"])
    ap.add_argument("--dest", default="~/paper2_copy")
    ap.add_argument("--max-price", type=float, default=10.0)
    ap.add_argument("--max-hours", type=float, default=30.0)
    ap.add_argument("--ssh-key", default="~/.ssh/lambda_nopass")
    ap.add_argument("--skip-label-tables", action="store_true", default=True,
                    help="the default, always on: the two clinical label tables are left out of the copy")
    a = ap.parse_args()
    sys.exit({"dryrun": cmd_dryrun, "run": cmd_run, "status": cmd_status, "stop": cmd_stop}[a.command](a) or 0)


if __name__ == "__main__":
    main()
