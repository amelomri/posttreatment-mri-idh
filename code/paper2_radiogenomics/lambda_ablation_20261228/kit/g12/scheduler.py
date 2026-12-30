"""The run on the instance (started by remote/run.sh inside tmux / nohup; independent of the Mac and of SSH).

Phase 0  environment, nnU-Net checkpoints, inputs (SHA-256), lock, disk, preprocessing cache, GPU calibration
Phase 1  (a) automatic masks of the eligible development patients  || (b) Stage 4: arm A, 2 folds, 1 seed, SHUFFLED
         labels -> REPORT_STAGE4.md; (b) failing is FATAL
Phase 2  starts when (b) passes: one GPU queue in the priority order of configs/ablation.yaml (masks may still run)
Phase 3  reports as each group finishes: REPORT_GATE1.md (arm A done; comparators added as they finish),
         REPORT_GATE2.md (arms A, B, C done; D added)

Job queue: queue.json (pending / running / done / failed / dropped), written atomically by this process only. A
finished job is never repeated (DONE marker); a running job at a restart resumes from its last checkpoint. A job that
runs out of GPU memory is re-queued with a 1.5x memory estimate (after 2 such failures it runs alone); any other
failure is retried once, then the job is marked failed and the others continue. FATAL (stops everything): separation
violation, missing / changed input, corrupt split, lock mismatch, Stage 4 failure.

Limits: none since 2026-12-01 (max_hours / max_cost_usd null). If set (rehearsal G12_MAX_HOURS): at the limit
minus stop_margin_min the running jobs are stopped (they checkpoint every epoch), reports written, everything saved;
run.sh then terminates the instance. drop_order is empty: no job is ever dropped.
Helper instances (G12_PRIMARY set): g12/worker.py, same loop, shared job claims (configs/ablation.yaml "workers").
Exit codes: 0 finished, 3 limit reached, 4 stopped by request (STOP file), 70 fatal.
"""
import argparse
import os
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

from .common import EXIT_FATAL, EXIT_OOM, FatalError, cfg, env_path, heartbeat, last_heartbeat, log, now, read_json, \
    rehearsal, rh, run_dir, write_json
from . import jobs as J

PY = sys.executable


class Scheduler:
    def __init__(self, a):
        self.a = a
        self.C = cfg()
        self.C["gpu"]["max_parallel_jobs"] = rh("G12_MAX_PARALLEL", self.C["gpu"]["max_parallel_jobs"])
        self.R = run_dir()
        self.R.mkdir(parents=True, exist_ok=True)
        (self.R / "jobs").mkdir(exist_ok=True)
        (self.R / "logs").mkdir(exist_ok=True)
        self.qf = self.R / "queue.json"
        self.Q = read_json(self.qf) if self.qf.exists() else {"jobs": {}, "events": []}
        for j in self.Q["jobs"].values():          # a restart: running jobs resume from their checkpoint
            if j["state"] == "running":
                j["state"] = "pending"
                j["attempts"] = max(0, j["attempts"] - 1)     # an interrupted session is not a failed attempt
                self.event(f"{j['id']}: was running at the restart, re-queued (resumes from its checkpoint)")
        self.procs = RUNNING
        self.launch_epoch = float(os.environ.get("G12_LAUNCH_EPOCH") or time.time())
        self.price = float(os.environ.get("G12_PRICE") or 0.0)
        self.itype = os.environ.get("G12_INSTANCE_TYPE", "?")
        L = self.C["limits"]
        lim_cost_h = L["max_cost_usd"] / self.price if L["max_cost_usd"] and self.price > 0 else float("inf")
        self.limit_h = min(rh("G12_MAX_HOURS", float(L["max_hours"] or "inf")), lim_cost_h)
        self.ncores = os.cpu_count() or 8
        self.mem = {}                               # memory estimate (GB) per group
        self.last_sync = time.time()
        self.last_status = 0
        self.last_estimate = 0
        self.dropped = list(self.Q.get("dropped", []))
        self.evals = {}                             # background evaluations (CPU only): what -> Popen
        self.eval_again = set()
        self.last_activity = time.time()            # last job start / end / progress (stuck-run rule)
        self.evaluated = set(self.Q.get("evaluated", []))

    # -------------------------------------------------------------------------------------------- bookkeeping
    def event(self, msg):
        log(msg)
        self.Q.setdefault("events", []).append(f"{now()} {msg}")

    def save(self):
        self.Q["dropped"], self.Q["evaluated"] = self.dropped, sorted(self.evaluated)
        write_json(self.qf, self.Q)

    def add(self, specs):
        for s in specs:
            if s["id"] not in self.Q["jobs"]:
                s = dict(s, state="done" if J.done(s["id"]) else "pending", attempts=0, oom=0, exclusive=False)
                self.Q["jobs"][s["id"]] = s
        self.save()

    def elapsed_h(self):
        return (time.time() - self.launch_epoch) / 3600

    def state(self, **kw):
        s = dict(instance_type=self.itype, price_per_hour=self.price, launch_epoch=self.launch_epoch,
                 elapsed_hours=self.elapsed_h(), cost_usd=self.elapsed_h() * self.price, limit_hours=self.limit_h,
                 updated=now(), phase=self.Q.get("phase"))
        s.update(kw)
        write_json(self.R / "state.json", s)

    # -------------------------------------------------------------------------------------------- phase 0
    def phase0(self):
        from . import envcheck, inputs
        from .dataset import build_cache
        from .lock import verify
        self.Q["phase"] = "0: checks"
        self.state()
        t0 = time.time()
        gpu = not self.a.no_gpu
        envcheck.check_env(require_gpu=gpu)
        heartbeat()
        envcheck.check_nnunet()
        heartbeat()
        envcheck.check_inputs()
        heartbeat()
        verify(require=True)
        log("lock verified (pre-registration, code, split, inputs)")
        S = inputs.scans()
        L = inputs.labels_table()
        if not rehearsal() and (S.patient_id.nunique() != 189 or len(S) != 380 or len(L) != 189):
            raise FatalError(f"development set: {S.patient_id.nunique()} patients / {len(S)} examinations / "
                             f"{len(L)} labels (expected 189 / 380 / 189)")
        envcheck.check_disk(len(S))
        self.Q["phase"] = "0: preprocessing"
        self.state()
        build_cache(S, max(2, self.ncores - 2))
        heartbeat()
        if gpu:
            cal = envcheck.calibrate()
        else:
            cal = read_json(self.R / "calibration.json")["archs"] if (self.R / "calibration.json").exists() else \
                envcheck.calibrate(os.environ.get("G12_DEVICE", "cpu"), steps=1)
        self.set_memory(cal)
        self.event(f"phase 0 passed in {(time.time() - t0) / 60:.1f} min")
        self.Q["phase0_done"] = now()
        self.save()

    def set_memory(self, cal):
        ctx = 1.5                                   # CUDA context + allocator fragmentation (GB)
        arch = {"armA": "region_token", "armB": "region_token", "armC": "region_token", "armD": "region_token",
                "imaging_only": "imaging_only", "resnet18": "resnet18", "multitask": "multitask", "robust": "region_token",
                "abl1_no_region_tokens": "region_token", "abl2_no_absent_token": "region_token",     # ablations
                "abl3_tokens_no_transformer": "region_token"}              # (arm A's estimate: an upper bound)
        for g, a_ in arch.items():
            pk = cal.get(a_, {}).get("peak_gb", float("nan"))
            self.mem[g] = (pk * 1.25 + ctx) if pk == pk else 12.0
        self.mem["stage4"] = self.mem["armA"]
        self.mem["masks"] = 10.0
        self.Q["memory_estimates_gb"] = {k: round(v, 1) for k, v in self.mem.items()}
        self.save()

    # -------------------------------------------------------------------------------------------- running jobs
    def budget(self):
        G = self.C["gpu"]
        return G["total_gb"] * G["safety_fraction"]

    def running(self):
        return [self.Q["jobs"][i] for i in self.procs]

    def can_start(self, j):
        run = self.running()
        if not run:
            return True
        if any(r.get("exclusive") for r in run) or j.get("exclusive"):
            return False
        if len(run) >= self.C["gpu"]["max_parallel_jobs"]:
            return False
        if j["kind"] == "masks" and any(r["kind"] == "masks" for r in run):
            return False                            # one mask job at a time
        used = sum(self.mem.get(r["group"], 12.0) for r in run)
        return used + self.mem.get(j["group"], 12.0) <= self.budget()

    def workers(self):
        n_train = self.parallel()
        masks = 4 if any(r["kind"] == "masks" for r in self.running()) else 0
        return min(12, max(2, (self.ncores - self.C["cpu"]["reserve_cores"] - masks) // n_train))

    def parallel(self):
        """training jobs that fit at once (memory estimate of the region-token jobs, the bulk of the queue)"""
        return max(1, min(self.C["gpu"]["max_parallel_jobs"], int(self.budget() // max(1.0, self.mem.get("armA", 12.0)))))

    def cmd(self, j):
        if j["kind"] == "masks":
            return [PY, "-m", "g12.masks", "--source", j["source"], "--out", str(self.R / "masks")]
        c = [PY, "-m", "g12.train", "--variant", j["variant"], "--fold", str(j["fold"]), "--seed", str(j["seed"]),
             "--labels", j["labels"], "--out", str(J.job_dir(j["id"])), "--workers", str(self.workers())]
        if j.get("perm_seed") is not None:
            c += ["--perm-seed", str(j["perm_seed"])]
        if rehearsal() and os.environ.get("G12_EPOCHS"):
            c += ["--epochs", os.environ["G12_EPOCHS"]]
        return c

    def start(self, j):
        lf = self.R / "logs" / f"{j['id']}.log"
        th = str(rh("G12_OMP", 2))                  # GPU jobs: the CPU only feeds the data loaders
        env = dict(os.environ, OMP_NUM_THREADS=th, MKL_NUM_THREADS=th, PYTHONUNBUFFERED="1")
        p = subprocess.Popen(self.cmd(j), stdout=open(lf, "a"), stderr=subprocess.STDOUT, env=env,
                             cwd=str(Path(__file__).resolve().parents[1]), start_new_session=True)
        self.procs[j["id"]] = p
        self.last_activity = time.time()
        j.update(state="running", started=now(), attempts=j["attempts"] + 1)
        self.event(f"start {j['id']} (attempt {j['attempts']}, est. {self.mem.get(j['group'], 12):.1f} GB, "
                   f"{len(self.procs)} running)")
        self.save()

    def reap(self):
        for jid, p in list(self.procs.items()):
            rc = p.poll()
            if rc is None:
                continue
            del self.procs[jid]
            self.last_activity = time.time()
            j = self.Q["jobs"][jid]
            j["rc"], j["finished"] = rc, now()
            if rc == 0 and J.done(jid):
                if j["kind"] == "train":
                    au = J.job_dir(jid) / "audit.json"
                    if not au.exists() or read_json(au)["violation"]:
                        raise FatalError(f"separation audit failed or missing for {jid}")
                j["state"] = "done"
                self.event(f"done {jid}")
                self.after_done(j)
            elif rc == EXIT_FATAL:
                raise FatalError(f"job {jid} reported a fatal condition (log logs/{jid}.log)")
            elif rc == EXIT_OOM:
                j["oom"] += 1
                self.mem[j["group"]] = self.mem.get(j["group"], 12.0) * 1.5
                if j["oom"] >= 2:
                    j["exclusive"] = True
                if j["oom"] > self.C["gpu"]["oom_retries"]:
                    j["state"] = "failed"
                    self.event(f"FAILED {jid}: out of GPU memory {j['oom']} times (also alone)")
                else:
                    j["state"] = "pending"
                    j["attempts"] -= 1                  # out of memory is not a failed attempt
                    self.event(f"{jid}: out of GPU memory, re-queued (memory estimate of {j['group']} now "
                               f"{self.mem[j['group']]:.1f} GB{'; will run alone' if j['exclusive'] else ''})")
            else:
                if j["attempts"] <= self.C["retries"]:
                    j["state"] = "pending"
                    self.event(f"{jid} failed (exit {rc}); retried once (log logs/{jid}.log)")
                else:
                    j["state"] = "failed"
                    self.event(f"FAILED {jid} (exit {rc}) after a retry; the other jobs continue")
            self.save()

    def check_hung(self, minutes=45):
        """a job whose progress file (training) or log (masks) has not changed for `minutes` is killed; reap() then
        treats it as a failed attempt (retried once)"""
        lim = rh("G12_HUNG_MIN", float(minutes)) * 60
        for jid, p in list(self.procs.items()):
            j = self.Q["jobs"][jid]
            f = (J.job_dir(jid) / "progress.json") if j["kind"] == "train" else None
            if f is None or not f.exists():
                f = self.R / "logs" / f"{jid}.log"
            if f.exists() and time.time() - f.stat().st_mtime > lim:
                self.event(f"{jid}: no progress for {lim / 60:.0f} min, killed (counted as a failed attempt)")
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except Exception:
                    pass

    def check_stuck(self):
        """no job progress AND the GPU idle for limits.stuck_minutes: FATAL (save, FAILURE.md, terminate)"""
        lim = rh("G12_STUCK_MIN", float(self.C["limits"]["stuck_minutes"])) * 60
        for jid in self.procs:
            j = self.Q["jobs"][jid]
            for f in (J.job_dir(jid) / "progress.json", self.R / "logs" / f"{jid}.log"):
                if f.exists():
                    self.last_activity = max(self.last_activity, f.stat().st_mtime)
        if time.time() - self.last_activity < lim:
            return
        util = None
        try:
            o = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=10)
            util = float(o.stdout.strip().split()[0])
        except Exception:
            util = 0.0                              # no nvidia-smi (rehearsal): treated as idle
        if util < 5:
            raise FatalError(f"stuck run: no job progress for {lim / 60:.0f} min and the GPU idle ({util:.0f}%)")

    def pending(self):
        return sorted((j for j in self.Q["jobs"].values() if j["state"] == "pending"),
                      key=lambda j: (j["priority"], j["kind"] != "train", j["id"]))

    def schedule(self):
        for j in self.pending():
            if self.can_start(j):
                self.start(j)
            elif j.get("exclusive"):
                break                               # a job that must run alone: start nothing else until it runs

    def stop_all(self, why):
        for jid, p in list(self.procs.items()):
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except Exception:
                pass
        t0 = time.time()
        while self.procs and time.time() - t0 < 60:
            for jid, p in list(self.procs.items()):
                if p.poll() is not None:
                    self.Q["jobs"][jid]["state"] = "pending"
                    del self.procs[jid]
            time.sleep(2)
        for jid, p in list(self.procs.items()):
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
            self.Q["jobs"][jid]["state"] = "pending"
            del self.procs[jid]
        self.event(f"all jobs stopped ({why}); they resume from their last checkpoint in a later run")
        self.save()

    # -------------------------------------------------------------------------------------------- evaluation
    def group_complete(self, group):
        js = [j for j in self.Q["jobs"].values() if j["group"] == group]
        return bool(js) and all(j["state"] == "done" for j in js)

    def evaluate(self, what, wait=True):
        """wait=True: blocking (the Stage 4 decision, the final reports). wait=False: in the background on the CPU while
        the GPU queue continues; a request while the same evaluation runs is repeated once it has finished."""
        lf = open(self.R / "logs" / "evaluate.log", "a")
        args = dict(stdout=lf, stderr=subprocess.STDOUT, cwd=str(Path(__file__).resolve().parents[1]),
                    env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
        if wait:
            rc = subprocess.call([PY, "-m", "g12.evaluate", what], **args)
            self.event(f"evaluation {what}: exit {rc}")
            return rc
        if what in self.evals and self.evals[what].poll() is None:
            self.eval_again.add(what)
            return None
        self.evals[what] = subprocess.Popen([PY, "-m", "g12.evaluate", what], **args)
        self.event(f"evaluation {what} started in the background (CPU)")
        return None

    def reap_evals(self, wait=False):
        for what, p in list(self.evals.items()):
            if wait:
                p.wait()
            if p.poll() is not None:
                del self.evals[what]
                self.event(f"evaluation {what}: exit {p.returncode}")
                if what in self.eval_again:
                    self.eval_again.discard(what)
                    if not wait:
                        self.evaluate(what, wait=False)

    def after_done(self, j):
        g = j["group"]
        if g in ("stage4", "masks") and self.group_complete("masks") and "masks_report" not in self.evaluated \
                and self.group_complete("stage4"):
            self.evaluate("stage4", wait=False)
            self.evaluated.add("masks_report")
        G1 = self.C["gate1"]
        if g == G1["proposed"] or g in G1["additional_deep"]:
            if self.group_complete(G1["proposed"]):
                self.evaluate("gate1", wait=False)
        G2 = self.C["gate2"]
        if g in [G2["reference"]] + G2["arms"] + G2["descriptive"]:
            if all(self.group_complete(v) for v in [G2["reference"]] + G2["arms"]):
                self.evaluate("gate2", wait=False)

    # -------------------------------------------------------------------------------------------- limits, status
    def job_minutes(self, group):
        ms = []
        for j in self.Q["jobs"].values():
            if j["group"] == group and j["state"] == "done" and j["kind"] == "train":
                f = J.job_dir(j["id"]) / "metrics.json"
                if f.exists():
                    ms.append(read_json(f)["minutes"])
        return sum(ms) / len(ms) if ms else None

    def estimate(self):
        """remaining wall-clock hours of the queue (job minutes measured so far, parallel slots in use)"""
        ref = self.job_minutes("armA") or self.job_minutes("stage4")
        if ref is None:
            return None
        cal = read_json(self.R / "calibration.json")["archs"] if (self.R / "calibration.json").exists() else {}
        base = cal.get("region_token", {}).get("sec_per_step") or 1.0
        rel = {"resnet18": (cal.get("resnet18", {}).get("sec_per_step") or base) / base,
               "multitask": (cal.get("multitask", {}).get("sec_per_step") or base) / base,
               "imaging_only": 1.0}
        tot = 0.0
        for j in self.Q["jobs"].values():
            if j["state"] in ("pending", "running") and j["kind"] == "train":
                m = self.job_minutes(j["group"]) or ref * max(1.0, rel.get(j["group"], 1.0))
                if j["state"] == "running":
                    pf = J.job_dir(j["id"]) / "progress.json"
                    if pf.exists():
                        p = read_json(pf)
                        m *= max(0.0, 1 - (p["epoch"] + 1) / max(1, p["epochs"]))
                tot += m
        par = max(1, min(self.C["gpu"]["max_parallel_jobs"],
                         int(self.budget() // max(1.0, self.mem.get("armA", 12.0)))))
        return tot / 60 / par, par

    def check_limits(self):
        L = self.C["limits"]
        stop_at = self.limit_h - L["stop_margin_min"] / 60
        if self.elapsed_h() >= stop_at:
            return "limit"
        if time.time() - self.last_estimate > 600 and self.Q.get("phase", "").startswith("2"):
            self.last_estimate = time.time()
            e = self.estimate()
            if e:
                rem, par = e
                end = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + rem * 3600))
                txt = (f"{now()}: remaining about {rem:.1f} h with {par} parallel training jobs; estimated end {end} "
                       f"(instance clock); elapsed {self.elapsed_h():.1f} h, projected total "
                       f"{self.elapsed_h() + rem:.1f} h (safety limit {self.limit_h:.1f} h); projected cost "
                       f"${(self.elapsed_h() + rem) * self.price:.0f}")
                (self.R / "estimate.md").write_text(txt + "\n")
                for g in self.C["drop_order"]:
                    if self.elapsed_h() + rem <= stop_at:
                        break
                    if g in self.dropped:
                        continue
                    n = 0
                    for j in self.Q["jobs"].values():
                        if j["group"] == g and j["state"] == "pending":
                            j["state"] = "dropped"
                            n += 1
                    self.dropped.append(g)
                    self.event(f"DROPPED {n} pending jobs of {g}: the estimate ({self.elapsed_h() + rem:.1f} h) "
                               f"exceeds the limit ({stop_at:.1f} h)")
                    e = self.estimate()
                    rem = e[0] if e else rem
                self.save()
        return None

    def status(self, force=False):
        if not force and time.time() - self.last_status < 60:
            return
        self.last_status = time.time()
        from collections import Counter
        js = list(self.Q["jobs"].values())
        cnt = Counter(j["state"] for j in js)
        by = {}
        for j in js:
            by.setdefault(j["group"], Counter())[j["state"]] += 1
        gpu = "n/a"
        try:
            o = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
            u, t, g = [x.strip() for x in o.stdout.strip().split(",")]
            gpu = f"{int(u) / 1024:.1f} / {int(t) / 1024:.1f} GB used, utilisation {g}%"
        except Exception:
            pass
        est = (self.R / "estimate.md").read_text().strip() if (self.R / "estimate.md").exists() else "not yet"
        lines = [f"# STATUS ablation ({now()})", "",
                 f"- phase: {self.Q.get('phase')}",
                 f"- instance: {self.itype}; {self.elapsed_h():.2f} h since launch; cost so far about "
                 f"${self.elapsed_h() * self.price:.2f} (safety limit {self.limit_h:.1f} h)",
                 f"- jobs: {cnt.get('done', 0)} done, {cnt.get('running', 0)} running, {cnt.get('failed', 0)} failed, "
                 f"{cnt.get('pending', 0)} pending, {cnt.get('dropped', 0)} dropped"
                 + (f", {cnt['elsewhere']} done or running on another instance" if cnt.get("elsewhere") else ""),
                 f"- GPU: {gpu}",
                 f"- parallel training jobs (after the GPU calibration): {self.parallel()}; memory estimates (GB): "
                 f"{', '.join(f'{k} {v:.0f}' for k, v in sorted(self.mem.items()))}",
                 f"- estimate: {est}",
                 f"- dropped groups: {', '.join(self.dropped) or 'none'}",
                 "- reports: " + ", ".join(f"{r} {'yes' if (self.R / r).exists() else 'no'}"
                                           for r in ("ABLATION_RUN_SUMMARY.md",)),
                 "", "| group | done | running | pending | failed | dropped | other instance |",
                 "|---|---|---|---|---|---|---|"]
        for g, c in by.items():
            lines.append(f"| {g} | {c.get('done', 0)} | {c.get('running', 0)} | {c.get('pending', 0)} | "
                         f"{c.get('failed', 0)} | {c.get('dropped', 0)} | {c.get('elsewhere', 0)} |")
        lines += ["", "Running:"]
        for j in self.running():
            pf = J.job_dir(j["id"]) / "progress.json"
            pr = read_json(pf) if pf.exists() else {}
            lines.append(f"- {j['id']}: epoch {pr.get('epoch', '-')}/{pr.get('epochs', '-')}, "
                         f"{pr.get('sec_per_epoch', 0):.0f} s/epoch, since {j.get('started')}")
        lines += self.status_extra()
        lines += ["", "Last events:"] + [f"- {e}" for e in self.Q.get("events", [])[-15:]]
        (self.R / "STATUS.md").write_text("\n".join(lines) + "\n")
        self.state()

    def status_extra(self):
        return []

    def maybe_sync(self, force=False):
        if force or time.time() - self.last_sync > rh("G12_SYNC_MIN", float(self.C["sync_minutes"])) * 60:
            self.last_sync = time.time()
            if os.environ.get("G12_PERSIST"):
                from .sync import sync
                try:
                    sync()
                except Exception as e:
                    self.event(f"sync failed ({type(e).__name__}: {e}); retried at the next interval")

    def stop_requested(self):
        return (self.R / "STOP").exists() or (os.environ.get("G12_PERSIST") and
                                              (Path(os.environ["G12_PERSIST"]) / "STOP").exists())

    # -------------------------------------------------------------------------------------------- main loop
    def loop_until(self, cond):
        self.last_activity = time.time()            # phase 0 / phase changes are not "no progress"
        while True:
            heartbeat()
            self.check_hung()
            self.reap()
            self.reap_evals()
            self.check_stuck()
            if self.stop_requested():
                return "stop"
            lim = self.check_limits()
            if lim:
                return lim
            if cond():
                return "ok"
            self.schedule()
            self.status()
            self.maybe_sync()
            time.sleep(self.a.poll)

    def run(self):
        if self.Q.get("phase0_done"):
            self.event("restart of an earlier run: phase 0 is repeated on this instance (checks, preprocessing cache "
                       "on the local disk, GPU calibration); finished jobs are kept")
        self.phase0()                               # every session: a new instance has an empty local disk
        from .masks import assignments
        A = assignments()
        n_pat = A.patient_id.nunique()
        if not rehearsal() and n_pat != self.C["masks"]["expected_patients"]:
            raise FatalError(f"{n_pat} segmentation-eligible development patients (expected "
                             f"{self.C['masks']['expected_patients']})")
        self.add(J.stage4_jobs() + J.mask_jobs(sorted(A.source.unique())))
        self.Q["phase"] = "1: masks + Stage 4 (shuffled labels)"
        self.save()
        r = self.loop_until(lambda: all(self.Q["jobs"][j["id"]]["state"] in ("done", "failed")
                                        for j in J.stage4_jobs()))
        if r != "ok":
            return self.finish(r)
        if any(self.Q["jobs"][j["id"]]["state"] == "failed" for j in J.stage4_jobs()):
            raise FatalError("a Stage 4 job failed")
        rc = self.evaluate("stage4")
        if rc != 0:
            raise FatalError("Stage 4 check failed (REPORT_STAGE4.md): shuffled-label AUROC above the limit or "
                             "separation audit failed")
        self.event("Stage 4 check passed: phase 2 starts")
        self.add(J.phase2_jobs())
        self.Q["phase"] = "2: deep models (true labels)"
        self.save()
        r = self.loop_until(lambda: not self.procs and not self.pending())
        return self.finish(r)

    def finish(self, why):
        if self.procs:
            self.stop_all(why)
        self.Q["phase"] = f"3: final reports ({why})"
        self.save()
        self.reap_evals(wait=True)
        for w in ("stage4", "gate1", "gate2"):
            self.evaluate(w)
        if why == "limit":
            (self.R / "LIMIT_REACHED.md").write_text(
                f"# Limit reached ({now()})\n\n{self.elapsed_h():.2f} h of instance time, about "
                f"${self.elapsed_h() * self.price:.2f}; limit {self.limit_h:.1f} h (stop margin "
                f"{self.C['limits']['stop_margin_min']} min). Unfinished jobs resume from their checkpoints in a "
                f"later run (mac/go_ablation.sh with RESUME=<run id>).\n")
        self.Q["phase"] = f"done ({why})"
        self.status(force=True)
        self.save()
        return {"ok": 0, "limit": 3, "stop": 4}[why]


RUNNING = {}          # the scheduler's job processes (pid -> Popen), for kill_children()


def kill_children():
    """kill every job process group and every multiprocessing worker (e.g. frozen preprocessing workers): nothing may
    survive the scheduler, so that run.sh can copy everything and terminate the instance"""
    import multiprocessing
    for p in list(RUNNING.values()):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
    for c in multiprocessing.active_children():
        try:
            c.kill()
        except Exception:
            pass


def watchdog(R, minutes):
    """whole-run watch (thread): if the scheduler itself makes no progress for `minutes` (phase 0 included: checks,
    preprocessing, calibration), FAILURE.md is written and the process exits with code 70; run.sh then copies
    everything to amel-filesystem and terminates the instance. The training jobs have their own rules (45 min per job,
    60 min no progress and GPU idle)."""
    import threading

    def run():
        while True:
            time.sleep(30)
            idle = time.time() - last_heartbeat()
            if idle > minutes * 60:
                msg = f"stuck run: the scheduler made no progress for {idle / 60:.0f} min (phase 0 or the main loop)"
                log("FATAL: " + msg)
                try:
                    write_failure(R, msg, EXIT_FATAL)
                finally:
                    kill_children()
                    os._exit(EXIT_FATAL)
    threading.Thread(target=run, daemon=True).start()


def write_failure(R, msg, rc):
    tail = ""
    lf = R / "logs" / "scheduler.log"
    if lf.exists():
        tail = "\n".join(lf.read_text(errors="replace").splitlines()[-200:])
    q = read_json(R / "queue.json") if (R / "queue.json").exists() else {"jobs": {}}
    from collections import Counter
    c = Counter(j["state"] for j in q["jobs"].values())
    failed = [j["id"] for j in q["jobs"].values() if j["state"] == "failed"]
    txt = (f"# FAILURE ({now()})\n\n**What failed:** {msg}\n\nexit code {rc}; phase: {q.get('phase')}\n\n"
           f"**Job queue:** {dict(c)}; failed jobs: {failed or 'none'}\n\n"
           "**How to resume:** fix the cause, then run on the Mac `RESUME=<run id> bash mac/go_ablation.sh ...` (a new "
           "instance restores this run from amel-filesystem; finished jobs are not repeated, interrupted jobs resume "
           "from their last checkpoint).\n\n## Last 200 lines of logs/scheduler.log\n\n```\n" + tail + "\n```\n")
    (R / "FAILURE.md").write_text(txt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-gpu", action="store_true", help="rehearsal on the Mac")
    ap.add_argument("--poll", type=float, default=10.0)
    a = ap.parse_args()
    R = run_dir()
    R.mkdir(parents=True, exist_ok=True)
    watchdog(R, rh("G12_STUCK_MIN", float(cfg()["limits"]["stuck_minutes"])))
    try:
        from .ablation import Ablation             # ablation campaign: every instance (g12/ablation.py)
        s = Ablation(a)
        rc = s.run()
    except FatalError as e:
        log(str(e))
        traceback.print_exc()
        try:
            s.stop_all("fatal")
        except Exception:
            pass
        write_failure(R, e.msg, EXIT_FATAL)
        sys.exit(EXIT_FATAL)
    except Exception as e:
        traceback.print_exc()
        try:
            s.stop_all("crash")
        except Exception:
            pass
        write_failure(R, f"scheduler crashed: {type(e).__name__}: {e}", 1)
        sys.exit(1)
    sys.exit(rc)


if __name__ == "__main__":
    main()
