"""Helper instance next to the main run (operational change 2026-12-01; configs/stage6.yaml "workers").

The main run (instance 1) cannot be changed while it runs and cannot see the helpers. Each helper is a normal run (own
run folder, same frozen pre-registration, code, lock, split and inputs, own phase 0) that:
  - requires the main run's REPORT_STAGE4.md (amel-filesystem copy) to say PASSED: Stage 4 and the automatic masks
    are not repeated;
  - takes phase-2 jobs in the order workers.order, one at a time, and only after CLAIMING the job: the folder
    <claims>/<job id> is created on amel-filesystem (mkdir: only one instance can create it) with the owner, and
    DONE when the job is finished. A claim whose owner has shown no sign of life for claim_stale_minutes may be taken
    over (the owner is gone; the job restarts from the beginning);
  - never takes a job that is done anywhere (its own folder, a claim marked DONE, the main run's copy) or a job running
    in the main run's synced queue. The main run's own groups (workers.primary_groups: arms A and B, which it runs
    forward from fold 0) come last for the helpers and are taken from the END (fold 4, seed 2 first), so the two only
    meet in the middle (at most one run finished twice; the first finished result is used);
  - once every job of arms A and B is finished (in the main run or by a helper), writes STOP into the main run's
    amel-filesystem folder: the main run stops its current job, writes its reports, saves everything and terminates
    itself (otherwise it would go on with arm C, done by the helpers). Allowed by the investigator on 2026-12-01. The
    last helper does not end before that: with nothing left to claim it waits for the main run's current job;
  - writes merged reports (g12/merge.py) from all run folders: Gate 1 when arm A is finished, Gate 2 when arms A, B and
    C are finished, all reports when every phase-2 job is finished; copied to <claims>/../merged;
  - terminates its instance when no job is left that it could claim.
A job interrupted in the main run (e.g. by the STOP) is not continued from the main run's checkpoint: if it is not done
elsewhere, a helper trains it from the start (at most one job).
Environment (set by mac/go_worker_stage6.sh): G12_PRIMARY (main run folder on amel-filesystem, read; only STOP is
written there), G12_CLAIMS (shared claims folder), G12_WORKER_ID.
"""
import os
import subprocess
import time
from pathlib import Path

from .common import FatalError, env_path, now, read_json
from . import jobs as J
from .scheduler import PY, Scheduler


class Worker(Scheduler):
    def __init__(self, a):
        super().__init__(a)
        self.W = self.C["workers"]
        self.C["gpu"]["max_parallel_jobs"] = self.W["parallel_jobs"]
        self.P = env_path("G12_PRIMARY")
        self.CL = env_path("G12_CLAIMS")
        self.wid = os.environ.get("G12_WORKER_ID") or os.uname().nodename
        for d in (self.CL, self.CL / "_alive", self.CL / "_reports"):
            d.mkdir(parents=True, exist_ok=True)
        self.own_persist = env_path("G12_PERSIST")
        self.runs_root = self.own_persist.parent          # the helpers' run folders (amel-filesystem)
        self.merged_out = self.CL.parent / "merged"       # merged reports (amel-filesystem)
        self.stop_flag = self.CL / "_main_run_STOP_written"
        self.p_cache = (0.0, {"jobs": {}}, True)
        self.last_beat = 0.0
        self.last_merge_check = 0.0
        self.merge_proc, self.merge_what = None, None
        self.last_wait_log = 0.0

    # ---------------------------------------------------------------------------------------- the main run (read)
    def primary(self):
        """the main run's synced queue (up to sync_minutes old) and whether it is still alive"""
        t, Q1, alive = self.p_cache
        if time.time() - t < 30:
            return Q1, alive
        try:
            Q1 = read_json(self.P / "queue.json")
        except Exception:
            Q1 = {"jobs": {}}
        sums = self.P / "SHA256SUMS"                     # rewritten at every sync of the main run (every 15 min)
        age = time.time() - sums.stat().st_mtime if sums.exists() else float("inf")
        alive = not (self.P / "RUN_DONE").exists() and age < self.W["primary_dead_minutes"] * 60
        self.p_cache = (time.time(), Q1, alive)
        return Q1, alive

    def main_done(self, jid, Q1):
        return (self.P / "jobs" / jid / "DONE").exists() or Q1["jobs"].get(jid, {}).get("state") == "done"

    def done_where(self, jid, Q1):
        if J.done(jid):
            return "this helper"
        c = self.CL / jid / "DONE"
        if c.exists():
            return "helper " + (c.read_text().split() or ["?"])[0]
        if self.main_done(jid, Q1):
            return "main run"
        return None

    # ---------------------------------------------------------------------------------------- claims
    def beat(self):
        if time.time() - self.last_beat > 60:
            self.last_beat = time.time()
            (self.CL / "_alive" / self.wid).write_text(now() + "\n")

    def claim_state(self, jid):
        """None (free), 'mine', 'taken' or 'stale'"""
        d = self.CL / jid
        if not d.exists():
            return None
        o = d / "owner"
        try:
            owner = o.read_text().split()[0] if o.exists() else None
        except (IndexError, OSError):
            owner = None
        if owner == self.wid:
            return "mine"
        if (d / "DONE").exists():
            return "taken"
        hb = self.CL / "_alive" / owner if owner else None
        try:
            ref = hb.stat().st_mtime if hb is not None and hb.exists() else d.stat().st_mtime
        except OSError:
            return "taken"
        return "stale" if time.time() - ref > self.W["claim_stale_minutes"] * 60 else "taken"

    def claim(self, jid):
        st = self.claim_state(jid)
        if st == "mine":
            return True
        if st == "taken":
            return False
        d = self.CL / jid
        if st == "stale":
            try:
                os.rename(d, self.CL / f"_stale_{jid}_{self.wid}_{int(time.time())}")
            except OSError:
                return False
            self.event(f"{jid}: the claim's owner showed no sign of life for {self.W['claim_stale_minutes']} min; "
                       "claim taken over (the job starts from the beginning)")
        try:
            d.mkdir()
        except (FileExistsError, OSError):
            return False                            # another instance was faster
        (d / "owner").write_text(f"{self.wid} {now()}\n")
        return True

    def pending(self):
        """the helpers' order: workers.order; the main run's groups last and from the end (it runs them forward)"""
        ps = [j for j in self.Q["jobs"].values() if j["state"] == "pending"]
        own = sorted((j for j in ps if j["group"] not in self.W["primary_groups"]), key=lambda j: (j["priority"], j["id"]))
        main = sorted((j for j in ps if j["group"] in self.W["primary_groups"]), key=lambda j: j["id"], reverse=True)
        return own + sorted(main, key=lambda j: j["priority"])

    def blocked(self, j, Q1, alive):
        """why job j cannot be taken now (None = it can)"""
        if alive and Q1["jobs"].get(j["id"], {}).get("state") == "running":
            return "running in the main run"
        if self.claim_state(j["id"]) == "taken":
            return "claimed by another helper"
        return None

    # ---------------------------------------------------------------------------------------- the loop
    def schedule(self):
        self.beat()
        Q1, alive = self.primary()
        self.maybe_stop_primary(Q1, alive)
        self.maybe_merge()
        for j in self.pending():
            if len(self.procs) >= self.W["parallel_jobs"]:
                return
            w = self.done_where(j["id"], Q1)
            if w:
                j.update(state="elsewhere", where=w)
                self.event(f"{j['id']}: done on another instance ({w}); not repeated")
                self.save()
                continue
            if self.blocked(j, Q1, alive) or not self.can_start(j):
                continue
            if self.claim(j["id"]):
                self.start(j)

    def nothing_left(self):
        if self.procs:
            return False
        Q1, alive = self.primary()
        for j in self.pending():
            if not self.done_where(j["id"], Q1) and not self.blocked(j, Q1, alive):
                return False
        if alive and not self.stop_flag.exists():
            # the main run is still on its last arm A / B job: wait, then STOP it (else it would repeat arm C ...)
            if time.time() - self.last_wait_log > 600:
                self.last_wait_log = time.time()
                self.event("nothing left to claim; waiting for the main run's current arm A / B job, then STOP")
            self.last_activity = time.time()        # deliberate waiting, not a stuck run
            return False
        return True

    def after_done(self, j):
        (self.CL / j["id"] / "DONE").write_text(f"{self.wid} {now()}\n")
        self.maybe_merge(force=True)

    def maybe_stop_primary(self, Q1, alive):
        if not alive or self.stop_flag.exists():
            return
        ids = [j["id"] for j in J.phase2_jobs() if j["group"] in self.W["primary_groups"]]
        if not ids or not all(self.done_where(i, Q1) for i in ids):
            return
        msg = (f"{now()} STOP written by helper {self.wid}: every run of arms {', '.join(self.W['primary_groups'])} is "
               "finished (main run or helpers); the remaining jobs are done by the helpers (operational change "
               "2026-12-01, allowed by the investigator)")
        (self.P / "STOP").write_text(msg + "\n")
        self.stop_flag.write_text(msg + "\n")
        self.event("main run: " + msg)

    # ---------------------------------------------------------------------------------------- merged reports
    def roots(self):
        rs = [self.R, self.P]
        if self.runs_root.exists():
            rs += sorted(d for d in self.runs_root.iterdir() if d.is_dir() and d != self.own_persist)
        return [str(r) for r in rs]

    def files_done(self, groups, roots):
        ids = [j["id"] for j in J.phase2_jobs() if j["group"] in groups]
        return bool(ids) and all(any((Path(r) / "jobs" / i / "DONE").exists() for r in roots) for i in ids)

    def maybe_merge(self, force=False):
        if self.merge_proc is not None:
            if self.merge_proc.poll() is None:
                return
            self.event(f"merged reports ({self.merge_what}): exit {self.merge_proc.returncode}")
            self.merge_proc = None
        if not force and time.time() - self.last_merge_check < 300:
            return
        self.last_merge_check = time.time()
        roots = self.roots()
        steps = (("final", "all", [g["variant"] for g in self.C["phase2"]]),
                 ("gate2", "gate2", ["armA", "armB", "armC"]),
                 ("gate1", "gate1", ["armA"]))
        for name, what, groups in steps:
            if not self.files_done(groups, roots):
                continue
            try:
                (self.CL / "_reports" / name).mkdir()   # each merged report once, by one helper
            except (FileExistsError, OSError):
                return
            lf = open(self.R / "logs" / "merge.log", "a")
            self.merge_proc = subprocess.Popen(
                [PY, "-m", "g12.merge", "--out", str(self.R / "merged"), "--what", what,
                 "--publish", str(self.merged_out), "--roots", *roots],
                stdout=lf, stderr=subprocess.STDOUT, cwd=str(Path(__file__).resolve().parents[1]),
                env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
            self.merge_what = name
            self.event(f"merged reports ({name}) started in the background (CPU), from {len(roots)} run folders")
            return

    # ---------------------------------------------------------------------------------------- run, status, end
    def estimate(self):
        return None

    def status_extra(self):
        Q1, alive = self.primary()
        prim = [j for j in J.phase2_jobs() if j["group"] in self.W["primary_groups"]]
        n_main = sum(self.main_done(j["id"], Q1) for j in prim)
        claims = [d for d in self.CL.iterdir() if d.is_dir() and not d.name.startswith("_")]
        n_cd = sum((d / "DONE").exists() for d in claims)
        helpers = sorted(p.name for p in (self.CL / "_alive").iterdir())
        return ["", f"Helper {self.wid}: main run {self.P.name} {'alive' if alive else 'finished or gone'}; arms "
                    f"{'/'.join(self.W['primary_groups'])} done there {n_main}/{len(prim)}; STOP written to the main "
                    f"run: {'yes' if self.stop_flag.exists() else 'no'}; claims {len(claims)} ({n_cd} done) by helpers "
                    f"{', '.join(helpers)}; merged reports: "
                    + (", ".join(p.name for p in sorted((self.CL / "_reports").iterdir())) or "none yet")]

    def run(self):
        if self.Q.get("phase0_done"):
            self.event("restart of a helper run: phase 0 repeated, finished jobs kept, own claims kept")
        self.phase0()
        r4 = self.P / "REPORT_STAGE4.md"
        if not r4.exists() or "Stage 4 check: PASSED" not in r4.read_text():
            raise FatalError(f"the main run's Stage 4 report is missing or not PASSED ({r4}): no true-label training")
        self.event(f"helper {self.wid}: main run {self.P.name} Stage 4 PASSED (not repeated); claims in {self.CL}")
        pri = {g: i for i, g in enumerate(self.W["order"], start=1)}
        self.add([dict(s, priority=pri.get(s["group"], 99)) for s in J.phase2_jobs()])
        self.Q["phase"] = f"2: helper {self.wid} (jobs claimed on amel-filesystem)"
        self.save()
        r = self.loop_until(self.nothing_left)
        return self.finish(r)

    def finish(self, why):
        if self.procs:
            self.stop_all(why)
        self.Q["phase"] = f"3: helper ending ({why})"
        self.save()
        self.reap_evals(wait=True)
        if self.merge_proc is not None:
            self.merge_proc.wait()
        self.maybe_merge(force=True)                # the final merged reports, if this helper sees the last job done
        if self.merge_proc is not None:
            self.merge_proc.wait()
            self.event(f"merged reports ({self.merge_what}): exit {self.merge_proc.returncode}")
            self.merge_proc = None
        self.Q["phase"] = f"done ({why}): no job left to claim" if why == "ok" else f"done ({why})"
        self.status(force=True)
        self.save()
        return {"ok": 0, "limit": 3, "stop": 4}[why]
