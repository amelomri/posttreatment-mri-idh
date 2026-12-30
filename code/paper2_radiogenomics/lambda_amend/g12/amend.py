"""Final stage (development part): every instance (G12_ROLE=main or helper; same code, lock and inputs, own run folder)
claims its jobs through the shared claims folder G12_CLAIMS on amel-filesystem (g12/worker.py: mkdir claims, a
stale claim is taken over after workers.claim_stale_minutes). A finished job is copied to amel-filesystem BEFORE its
claim is marked DONE (the claim also records the owner's amel-filesystem run folder).
  1. phase 0 (checks, expert-mask preprocessing cache, GPU calibration), as Gates 1-2;
  2. the five fold-model mask jobs (masks__M20 .. M24), claimed; when all five are DONE anywhere, each instance copies
     the masks of every development examination from the owners' folders and builds its robust cache;
  3. the 15 segmentation-robust runs, claimed; a helper ends when nothing is left to claim;
  4. main run only: waits until every robust run is DONE anywhere, writes models.json (arm A = the Gates 1-2 runs in
     G12_ARMA_RUN, read only; robust = the owners' folders), runs post__rq3 and post__xai, writes REPORT_AMEND_RUN.md.
Nothing here reads a held-out, PDGM or UCSD-PTGBM patient."""
import os
import shutil
import time
from pathlib import Path

from .common import FatalError, env_path, heartbeat, now, write_json
from . import jobs as J
from .scheduler import PY
from .worker import Worker


class Stage6(Worker):
    def __init__(self, a):
        os.environ.setdefault("G12_PRIMARY", os.environ.get("G12_PERSIST", ""))
        super().__init__(a)
        self.role = os.environ.get("G12_ROLE", "helper")
        if self.role not in ("main", "helper", "detinf"):
            raise FatalError(f"G12_ROLE={self.role}")
        self.wid = os.environ.get("G12_WORKER_ID") or self.role

    # ------------------------------------------------------------------------- claims only (no main-run queue)
    def primary(self):
        return {"jobs": {}}, False

    def done_where(self, jid, Q1=None):
        if J.done(jid):
            return "this instance"
        c = self.CL / jid / "DONE"
        if c.exists():
            return (c.read_text().split() or ["?"])[0]
        return None

    def blocked(self, j, Q1=None, alive=None):
        return "claimed by another instance" if self.claim_state(j["id"]) == "taken" else None

    def maybe_stop_primary(self, Q1, alive):
        return

    def maybe_merge(self, force=False):
        return

    def claim(self, jid):
        ok = super().claim(jid)
        if ok:
            (self.CL / jid / "persist").write_text(str(self.own_persist) + "\n")
        return ok

    def owner_dir(self, jid):
        """amel-filesystem run folder of the instance that finished jid"""
        if J.done(jid):
            return self.own_persist
        return Path((self.CL / jid / "persist").read_text().strip())

    def after_done(self, j):
        self.maybe_sync(force=True)                 # the job is on amel-filesystem before its claim says DONE
        (self.CL / j["id"] / "DONE").write_text(f"{self.wid} {now()}\n")
        self.event(f"{j['id']}: copied to amel-filesystem, claim marked DONE")

    def cmd(self, j):
        if j["kind"] == "post" and j["what"] == "detinf":
            return [PY, "-m", "g12.detinf", "--models", str(self.R / "models.json"), "--out", str(J.job_dir(j["id"]))]
        if j["kind"] == "post":
            return [PY, "-m", "g12.post", j["what"], "--models", str(self.R / "models.json"),
                    "--out", str(J.job_dir(j["id"]))]
        return super().cmd(j)

    def all_done(self, specs):
        return all(self.done_where(s["id"]) for s in specs)

    def waiting(self, specs, what):
        """True once every job of specs is DONE anywhere; meanwhile (nothing of ours running) the wait is deliberate"""
        if self.procs:
            return False
        if self.all_done(specs):
            return True
        if not any(j["state"] == "pending" and not self.blocked(j) for j in self.pending()):
            self.last_activity = time.time()
            if time.time() - self.last_wait_log > 600:
                self.last_wait_log = time.time()
                self.event(f"waiting for {what} running on other instances")
        return False

    def nothing_left(self):
        if self.procs:
            return False
        for j in self.pending():
            if not self.done_where(j["id"]) and not self.blocked(j):
                return False
        return True

    def schedule(self):
        self.beat()
        for j in self.pending():
            if len(self.procs) >= self.W["parallel_jobs"]:
                return
            w = self.done_where(j["id"])
            if w and w != "this instance":
                j.update(state="elsewhere", where=w)
                self.event(f"{j['id']}: done on another instance ({w}); not repeated")
                self.save()
                continue
            if self.blocked(j) or not self.can_start(j):
                continue
            if self.claim(j["id"]):
                self.start(j)

    # ------------------------------------------------------------------------- masks for the robust cache
    def gather_masks(self):
        from . import inputs
        S = inputs.scans()
        dst = self.R.parent.parent / "masks_all"     # local disk, outside the synced run folder
        n = 0
        for spec in J.mask_jobs():
            k = spec["source"].split(":")[1]
            src = (self.R if J.done(spec["id"]) else self.owner_dir(spec["id"])) / "masks"
            for sid in S.scan_id:
                f = src / sid / f"M2_f{k}.nii.gz"
                if not f.exists():
                    raise FatalError(f"fold mask missing on amel-filesystem: {f}")
                t = dst / sid / f.name
                if not t.exists():
                    t.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, t)
                n += 1
                heartbeat()
        self.event(f"fold-model masks gathered: {n} files ({len(S)} examinations x 5 fold models)")
        return dst

    # ------------------------------------------------------------------------- run
    def run_detinf(self):
        """amendment B: one instance, no claims needed (one job); models found in the Gates 1-2 and stage-6 runs"""
        self.phase0()
        roots = [Path(r) for r in os.environ["G12_MODEL_ROOTS"].split(":") if r]
        M = {}
        for v in self.C["detinf"]["models"]:
            M[v] = {}
            for k in J.folds():
                for s in J.seeds_of("armA"):
                    jid = J.train_id(v, "true", k, s)
                    hit = sorted((r / "jobs" / jid for r in roots if (r / "jobs" / jid / "DONE").exists()),
                                 key=lambda d: (d / "DONE").stat().st_mtime)    # first finished (addendum item 5)
                    if not hit:
                        raise FatalError(f"{jid}: no finished run in {[str(r) for r in roots]}")
                    M[v][f"f{k}_s{s}"] = str(hit[0])
        write_json(self.R / "models.json", M)
        from .common import sha256
        write_json(self.R / "models_sha256.json", {v: {k: sha256(Path(d) / "best.pt") for k, d in m.items()} for v, m in M.items()})
        self.event("models.json: " + ", ".join(f"{v} {len(d)} runs" for v, d in M.items()))
        job = dict(id="post__detinf", kind="post", group="post", what="detinf", priority=9)
        self.add([job])
        self.Q["phase"] = "B: deterministic re-inference"
        self.save()
        r = self.loop_until(lambda: not self.procs and self.Q["jobs"]["post__detinf"]["state"] in ("done", "failed"))
        if self.Q["jobs"]["post__detinf"]["state"] == "failed":
            raise FatalError("deterministic re-inference failed (logs/post__detinf.log)")
        return self.finish(r)

    def run(self):
        if self.role == "detinf":
            return self.run_detinf()
        from . import inputs
        from .dataset import build_robust_cache
        self.phase0()
        self.event(f"{self.role} {self.wid}: claims in {self.CL}")
        masks = J.mask_jobs()
        self.add(masks)
        self.Q["phase"] = f"1: fold-model masks ({self.role} {self.wid})"
        self.save()
        r = self.loop_until(lambda: self.waiting(masks, "fold-model mask jobs"))
        if r != "ok":
            return self.finish(r)
        dst = self.gather_masks()
        self.Q["phase"] = "1: robust cache"
        self.save()
        build_robust_cache(inputs.scans(), dst, max(2, self.ncores - 2))
        robust = J.phase2_jobs()
        self.add(robust)
        self.Q["phase"] = f"2: segmentation-robust runs ({self.role} {self.wid}, claimed)"
        self.save()
        r = self.loop_until(self.nothing_left if self.role == "helper" else
                            lambda: self.waiting(robust, "robust runs"))
        if r != "ok" or self.role == "helper":
            return self.finish(r)
        arma = env_path("G12_ARMA_RUN")
        M = {"armA": {f"f{k}_s{s}": str(arma / "jobs" / J.train_id("armA", "true", k, s))
                      for k in J.folds() for s in J.seeds_of("armA")},
             "robust": {f"f{s_['fold']}_s{s_['seed']}": str(self.owner_dir(s_["id"]) / "jobs" / s_["id"])
                        for s_ in robust}}
        write_json(self.R / "models.json", M)
        post = J.post_jobs()
        self.add(post)
        self.Q["phase"] = "3: RQ3 and XAI inference (main run)"
        self.save()
        r = self.loop_until(lambda: not self.procs and all(self.Q["jobs"][p["id"]]["state"] in ("done", "failed")
                                                            for p in post))
        return self.finish(r)

    def finish(self, why):
        if self.procs:
            self.stop_all(why)
        self.Q["phase"] = f"4: ending ({why})"
        self.save()
        if self.role in ("main", "detinf"):
            self.evaluate("amend")
        self.Q["phase"] = f"done ({why})"
        self.status(force=True)
        self.save()
        return {"ok": 0, "limit": 3, "stop": 4}[why]

    def status_extra(self):
        claims = [d for d in self.CL.iterdir() if d.is_dir() and not d.name.startswith("_")]
        n_cd = sum((d / "DONE").exists() for d in claims)
        inst = sorted(p.name for p in (self.CL / "_alive").iterdir())
        return ["", f"{self.role} {self.wid}: claims {len(claims)} ({n_cd} done) by {', '.join(inst)}"]
