"""Claim loop of one instance (main or helper), after its A0 gate passed. Every instance builds the SAME job list
(fin.jobs.all_jobs, from inputs_final only) and claims jobs through the run's NEW claims folder on amel-filesystem:
  claim   = mkdir claims/<job> (atomic: only one instance can create it) + owner file "<worker> <time>"
  alive   = claims/_alive/<worker>, rewritten every minute while the runner lives
  DONE    = claims/<job>/DONE, written only after the job folder is copied to amel-filesystem and verified
  stale   = the owner's alive file is older than claim_stale_minutes (75 > the 60-min stuck guard, so the owner is
            gone: its instance stopped itself): the claim folder is renamed _stale_* and the job starts again
            from the beginning on the instance that takes it (a job is never run twice at the same time)
At most one GPU job (masks, inference) and one CPU job (conditions, radiomics) at a time per instance. The main
instance alone runs "gather" when every other job is DONE. A helper ends when nothing is left that it could claim.
A failed job writes claims/STOP (with the reason): every instance stops its jobs, saves and terminates itself.
  python -m fin.runner --role main|helper"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from .common import cfg, local, log, now, rehearsal, shared, worker
from .jobs import all_jobs


class Runner:
    def __init__(self, role):
        self.role = role
        self.R = cfg()["runner"]
        self.CL = shared() / "claims"
        for d in (self.CL, self.CL / "_alive", shared() / "jobs", shared() / "masks", shared() / "conds"):
            d.mkdir(parents=True, exist_ok=True)
        self.wid = worker()
        self.jobs = all_jobs()
        self.kind = {j: k for j, k, _ in self.jobs}
        self.needs = {j: n for j, _, n in self.jobs}
        self.running = {}                      # slot -> (job, Popen, start)
        self.last_beat = 0
        self.beat_file = local() / "runner_beat"
        log(f"runner {self.wid} ({role}): {len(self.jobs)} jobs in the plan")

    # ------------------------------------------------------------------------------------------- claims
    def beat(self, force=False):
        if force or time.time() - self.last_beat > 60:
            self.last_beat = time.time()
            (self.CL / "_alive" / self.wid).write_text(now() + "\n")
            self.beat_file.write_text(now() + "\n")

    def done(self, j):
        return (self.CL / j / "DONE").exists()

    def state(self, j):
        d = self.CL / j
        if not d.exists():
            return "free"
        if (d / "DONE").exists():
            return "done"
        if (d / "FAILED").exists():
            return "failed"
        try:
            owner = (d / "owner").read_text().split()[0]
        except (OSError, IndexError):
            owner = None
        if owner == self.wid:
            return "mine"
        hb = self.CL / "_alive" / owner if owner else d
        try:
            age = time.time() - (hb.stat().st_mtime if hb.exists() else d.stat().st_mtime)
        except OSError:
            return "taken"
        return "stale" if age > self.R["claim_stale_minutes"] * 60 else "taken"

    def claim(self, j):
        st = self.state(j)
        if st == "mine":                        # this worker's own claim from before a restart (RESUME)
            (self.CL / j / "owner").write_text(f"{self.wid} {now()} (resumed)\n")
            return True
        if st == "stale":
            try:
                os.rename(self.CL / j, self.CL / f"_stale_{j}_{self.wid}_{int(time.time())}")
                log(f"{j}: owner silent for > {self.R['claim_stale_minutes']} min: claim taken over (restart)")
            except OSError:
                return False
        elif st != "free":
            return False
        try:
            (self.CL / j).mkdir()
        except OSError:
            return False                        # another instance was faster
        (self.CL / j / "owner").write_text(f"{self.wid} {now()}\n")
        return True

    # ------------------------------------------------------------------------------------------- loop
    def stop_requested(self):
        for f in (self.CL / "STOP", local() / "STOP"):
            if f.exists():
                return f.read_text().strip() or "STOP"
        return None

    def start(self, slot, j):
        py = os.environ.get("FIN_G0_PY") if j.startswith("rad__") else sys.executable
        env = dict(os.environ, FIN_BEAT_FILE=str(local() / f"beat_{slot}"))
        if j.startswith("rad__"):
            env["PYTHONPATH"] = os.environ.get("FIN_G0_PYTHONPATH", "")
        logf = open(local() / "logs" / f"{j}.log", "a")
        p = subprocess.Popen([py, "-m", "fin.jobrun", j], stdout=logf, stderr=subprocess.STDOUT, env=env,
                             cwd=str(Path(__file__).resolve().parents[1]))
        (local() / f"beat_{slot}").write_text(now() + f" start {j}\n")
        self.running[slot] = (j, p, time.time())
        log(f"[{slot}] started {j}")

    def candidates(self, slot):
        out = []
        for j, k, n in self.jobs:
            if k != slot and not (k == "main" and slot == "gpu" and self.role == "main"):
                continue
            if k == "main" and self.role != "main":
                continue
            if any(j == x[0] for x in self.running.values()):
                continue
            if self.state(j) in ("done", "taken", "failed"):
                continue
            if all(self.done(x) for x in n):
                out.append(j)
        return out

    def finished(self):
        need = [j for j, k, _ in self.jobs if k != "main" or self.role == "main"]
        return all(self.done(j) for j in need)

    def nothing_left(self):
        """helper: every job is done or claimed by a live owner, and nothing runs here"""
        if self.running:
            return False
        for j, k, _ in self.jobs:
            if k == "main":
                continue
            if self.state(j) in ("free", "stale", "mine"):
                return False
        return True

    def loop(self):
        (local() / "logs").mkdir(parents=True, exist_ok=True)
        while True:
            self.beat()
            why = self.stop_requested()
            if why:
                self.kill_all()
                log(f"STOP: {why}")
                return 4
            for slot, (j, p, t0) in list(self.running.items()):
                rc = p.poll()
                if rc is None:
                    bf = local() / f"beat_{slot}"
                    idle = time.time() - bf.stat().st_mtime if bf.exists() else 0
                    if idle > self.R["stuck_minutes"] * 60:
                        log(f"[{slot}] {j}: no progress for {idle / 60:.0f} min: stuck-run guard; this instance stops "
                            f"(its claims become stale after {self.R['claim_stale_minutes']} min and are taken over)")
                        self.kill_all()
                        return 5
                    continue
                del self.running[slot]
                if rc != 0:
                    msg = f"{now()} job {j} failed on {self.wid} (exit {rc}); every instance stops"
                    (self.CL / "STOP").write_text(msg + "\n")
                    self.kill_all()
                    log(msg)
                    return 70
                log(f"[{slot}] {j} finished in {(time.time() - t0) / 60:.1f} min")
            if self.finished() and not self.running:
                log("every job of the plan is DONE")
                return 0
            if self.role == "helper" and self.nothing_left():
                log("nothing left to claim (the remaining jobs run on other live instances)")
                return 0
            for slot in ("gpu", "cpu"):
                if slot in self.running:
                    continue
                for j in self.candidates(slot):
                    if self.claim(j):
                        self.start(slot, j)
                        break
            time.sleep(float(os.environ["FIN_POLL"]) if rehearsal() and os.environ.get("FIN_POLL")
                       else self.R["poll_seconds"])

    def kill_all(self):
        for slot, (j, p, _) in list(self.running.items()):
            p.terminate()
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()
            log(f"[{slot}] {j} stopped")
        self.running.clear()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["main", "helper"], required=True)
    a = ap.parse_args()
    sys.exit(Runner(a.role).loop())


if __name__ == "__main__":
    main()
