"""Ablation campaign (AMENDMENT_ablation_20261228.md): A1, A2, A3 of arm A (RT-Transformer + age), development
patients only. Every instance of the campaign runs this (remote/run.sh -> g12.scheduler -> Ablation), with its own
run folder and:
  G12_ABL_VARIANTS  the ablations this instance works on, in order (A1 / A2 / A3 or the full names). Three instances:
                    one ablation each. Fallback with one or two instances: several, in order (ABLATION_PREP.md).
  G12_CLAIMS        the campaign's claims folder on amel-filesystem, shared by all its instances: a fit or a pass is
                    claimed (mkdir: only one instance can create it) before it starts, so nothing runs twice; a finished
                    job is copied to amel-filesystem BEFORE its claim is marked DONE; the claim records the owner's
                    amel-filesystem run folder.
  G12_STAGE4_MASKS  out-of-fold Stage 4 automatic masks (Gates 1-2 run gate12_20261130_1451), pass "eligible"
  G12_INDEP_MASKS   independent nnU-Net masks (amendment A run nnunet_20261204_2303), pass "independent"
Per ablation: phase 1, its 15 fits (5 outer folds x seeds 0-2, arm A's training code; each fit writes the out-of-fold
predictions of THAT fit, oof_predictions.csv); phase 2, once its 15 fits are DONE anywhere, the two deterministic
re-inference passes of amendment B (g12/detinf.py: expert masks of every development examination + the automatic
masks; one row per fit, never a mean over seeds). An instance ends when nothing is left that it could do: every job of
its list is done, claimed by another live instance, or waits for fits held by another live instance (which has the
same ablation in its list and runs the passes). FITS_INDEX.csv lists every fit and pass with its files and SHA-256.
The run never terminates the instance (remote/run.sh): the results are copied to the Mac and verified first.
Nothing here reads a held-out, PDGM or UCSD-PTGBM patient."""
import os
import time
from pathlib import Path

import pandas as pd

from .common import FatalError, env_path, now, read_json, rehearsal, sha256, write_json
from . import inputs
from . import jobs as J
from .scheduler import PY
from .worker import Worker


class Ablation(Worker):
    def __init__(self, a):
        os.environ.setdefault("G12_PRIMARY", os.environ.get("G12_PERSIST", ""))
        super().__init__(a)
        names = self.C["short_names"]
        V = []
        for v in (os.environ.get("G12_ABL_VARIANTS") or "").split(","):
            v = names.get(v.strip(), v.strip())
            if not v:
                continue
            if v not in self.C["ablations"]:
                raise FatalError(f"G12_ABL_VARIANTS: unknown ablation {v}")
            V.append(v)
        if not V or len(set(V)) != len(V):
            raise FatalError("G12_ABL_VARIANTS must list one to three different ablations")
        self.variants = V[:1] if rehearsal() else V

    # ------------------------------------------------------------------------- claims only (no main run)
    def primary(self):
        return {"jobs": {}}, False

    def done_where(self, jid, Q1=None):
        if J.done(jid):
            return "this instance"
        c = self.CL / jid / "DONE"
        if c.exists():
            return (c.read_text().split() or ["?"])[0]
        return None

    def fit_ids(self, v):
        return [f["id"] for f in J.fit_jobs(v, 0)]

    def fits_done(self, v):
        return all(self.done_where(i) for i in self.fit_ids(v))

    def blocked(self, j, Q1=None, alive=None):
        if self.claim_state(j["id"]) == "taken":
            return "claimed by another instance"
        if j["kind"] == "post" and not self.fits_done(j["variant"]):
            return "waiting for the fits of its ablation"
        return None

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

    def fit_dir(self, fid):
        return J.job_dir(fid) if J.done(fid) else self.owner_dir(fid) / "jobs" / fid

    KEY_FILES = {"train": ("DONE", "audit.json", "best.pt", "oof_predictions.csv"),
                 "post": ("DONE", "detinf_predictions.csv")}

    def mark_done(self, j, tries=3):
        """the claim says DONE only once the job's key files are on amel-filesystem with the same SHA-256"""
        src, dst = J.job_dir(j["id"]), self.own_persist / "jobs" / j["id"]
        for t in range(tries):
            self.maybe_sync(force=True)
            if all((dst / f).exists() and sha256(dst / f) == sha256(src / f) for f in self.KEY_FILES[j["kind"]]):
                (self.CL / j["id"] / "DONE").write_text(f"{self.wid} {now()}\n")
                self.event(f"{j['id']}: copied to amel-filesystem (SHA-256 verified), claim marked DONE")
                return True
            if t < tries - 1:
                time.sleep(30)
        self.event(f"{j['id']}: copy to amel-filesystem NOT verified; claim not marked DONE (retried at the end)")
        return False

    def after_done(self, j):
        self.mark_done(j)

    def mark_left_over(self):
        for j in self.Q["jobs"].values():
            if j["state"] == "done" and J.done(j["id"]) and not (self.CL / j["id"] / "DONE").exists():
                self.mark_done(j, tries=2)

    def models_file(self, v):
        return self.R / f"models_{v}.json"

    def write_models(self, v):
        """the 15 fits of v (own folder or the owner's amel-filesystem folder), each with DONE and best.pt"""
        M = {}
        for f in J.fit_jobs(v, 0):
            d = self.fit_dir(f["id"])
            for need in ("DONE", "best.pt", "audit.json", "oof_predictions.csv"):
                if not (d / need).exists():
                    raise FatalError(f"{f['id']}: {need} missing in {d}")
            M[f"f{f['fold']}_s{f['seed']}"] = str(d)
        write_json(self.models_file(v), {v: M})
        write_json(self.R / f"models_sha256_{v}.json", {v: {k: sha256(Path(d) / "best.pt") for k, d in M.items()}})
        self.event(f"models_{v}.json: {len(M)} fits")

    def cmd(self, j):
        if j["kind"] == "post":
            return [PY, "-m", "g12.detinf", "--models", str(self.models_file(j["variant"])), "--variant", j["variant"],
                    "--scope", j["scope"], "--out", str(J.job_dir(j["id"]))]
        return super().cmd(j)

    def fail_blocked_posts(self):
        """a fit of this instance failed twice: the passes of its ablation cannot run here"""
        for j in self.Q["jobs"].values():
            if j["kind"] != "post" or j["state"] != "pending":
                continue
            bad = [f for f in self.fit_ids(j["variant"]) if self.Q["jobs"].get(f, {}).get("state") == "failed"]
            if bad:
                j["state"] = "failed"
                self.event(f"{j['id']}: not run, fit(s) {', '.join(bad)} failed")
                self.save()

    def schedule(self):
        self.beat()
        self.fail_blocked_posts()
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
                if j["kind"] == "post":
                    self.write_models(j["variant"])
                self.start(j)

    def nothing_left(self):
        if self.procs:
            return False
        for j in self.pending():
            if self.done_where(j["id"]) or self.claim_state(j["id"]) == "taken":
                continue
            if j["kind"] == "post" and not self.fits_done(j["variant"]) and all(
                    self.done_where(f) or self.claim_state(f) == "taken" for f in self.fit_ids(j["variant"])):
                continue                            # the instance holding the remaining fits runs this pass
            return False
        return True

    # ------------------------------------------------------------------------- checks of the automatic masks
    def check_masks(self):
        S = inputs.scans()
        E = inputs.eligibility()
        E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
        s4, ind = env_path("G12_STAGE4_MASKS"), env_path("G12_INDEP_MASKS")
        el = S[S.patient_id.isin(E.patient_id)]
        miss4 = [s for s in el.scan_id if not ((s4 / s / "auto.nii.gz").exists() and (s4 / s / "info.json").exists())]
        missi = [s for s in S.scan_id if not (ind / s / "indep.nii.gz").exists()]
        if not (ind / "DONE_indep").exists():
            missi.append("DONE_indep")
        if miss4 or missi:
            raise FatalError(f"automatic masks missing on amel-filesystem: Stage 4 {len(miss4)}, independent {len(missi)}")
        if not rehearsal() and (len(el) != self.C["expected_stage4_masks"] or len(S) != self.C["expected_indep_masks"]):
            raise FatalError(f"automatic masks: {len(el)} Stage 4 / {len(S)} independent (expected "
                             f"{self.C['expected_stage4_masks']} / {self.C['expected_indep_masks']})")
        self.event(f"automatic masks found: Stage 4 {len(el)} examinations, independent {len(S)} examinations")

    # ------------------------------------------------------------------------- run
    def run(self):
        if self.Q.get("phase0_done"):
            self.event("restart: phase 0 repeated on this instance; finished jobs and own claims kept")
        self.phase0()
        self.check_masks()
        specs = []
        for i, v in enumerate(self.variants):
            specs += J.fit_jobs(v, 10 * i + 1) + J.detinf_jobs(v, 10 * i + 2)
        self.add(specs)
        self.Q["phase"] = (f"1-2: fits + deterministic passes of {', '.join(self.variants)} "
                           f"(instance {self.wid}{', REHEARSAL' if rehearsal() else ''})")
        self.save()
        r = self.loop_until(self.nothing_left)
        return self.finish(r)

    def finish(self, why):
        if self.procs:
            self.stop_all(why)
        self.Q["phase"] = f"3: ending ({why})"
        self.save()
        self.reap_evals(wait=True)
        self.mark_left_over()
        try:
            self.summary(why)
        except Exception as e:                      # the summary must never block the final copy
            self.event(f"summary failed: {type(e).__name__}: {e}")
        self.Q["phase"] = f"done ({why})"
        self.status(force=True)
        self.save()
        return {"ok": 0, "limit": 3, "stop": 4}[why]

    def summary(self, why):
        """FITS_INDEX.csv (every fit and pass of this instance's list, wherever it ran) + ABLATION_RUN_SUMMARY.md"""
        rows = []
        for j in sorted(self.Q["jobs"].values(), key=lambda j: (j["priority"], j["id"])):
            w = self.done_where(j["id"])
            d = (J.job_dir(j["id"]) if w == "this instance" else
                 (self.owner_dir(j["id"]) / "jobs" / j["id"]) if w else None)
            r = dict(job=j["id"], kind=j["kind"], variant=j["variant"], fold=j.get("fold"), seed=j.get("seed"),
                     scope=j.get("scope"), state=j["state"], done_by=w or "", folder=str(d) if d else "")
            if d is not None and w == "this instance":
                m = read_json(d / "metrics.json") if (d / "metrics.json").exists() else {}
                if j["kind"] == "train":
                    r.update(minutes=m.get("minutes"), gpu_peak_gb=m.get("gpu_peak_gb"), best_epoch=m.get("best_epoch"),
                             oof_sha256=sha256(d / "oof_predictions.csv"), best_pt_sha256=sha256(d / "best.pt"))
                else:
                    s = read_json(d / "detinf_summary.json") if (d / "detinf_summary.json").exists() else {}
                    r.update(floor_max=s.get("floor_max"), vs_stored_max=s.get("vs_stored_max"),
                             conditions=s.get("conditions"),
                             predictions_sha256=sha256(d / "detinf_predictions.csv"))
            rows.append(r)
        X = pd.DataFrame(rows)
        X.to_csv(self.R / "FITS_INDEX.csv", index=False)
        n = X.state.value_counts().to_dict()
        md = [f"# Ablation run summary ({now()})", "",
              f"Instance {self.wid}; ablations {', '.join(self.variants)}; ended: {why}"
              + (" (REHEARSAL)" if rehearsal() else ""), "",
              f"Jobs: {n}. Each fit's out-of-fold predictions: jobs/<fit>/oof_predictions.csv; each pass: "
              "jobs/post__detinf-<scope>-<ablation>/detinf_predictions.csv (one row per fit). Index: FITS_INDEX.csv.", "",
              "| job | state | done by | minutes | GPU peak GB | best epoch | floor max |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            md.append(f"| {r['job']} | {r['state']} | {r['done_by']} | {r.get('minutes') or ''} | "
                      f"{r.get('gpu_peak_gb') or ''} | {r.get('best_epoch') if r.get('best_epoch') is not None else ''} | "
                      f"{r.get('floor_max') if r.get('floor_max') is not None else ''} |")
        (self.R / "ABLATION_RUN_SUMMARY.md").write_text("\n".join(md) + "\n")

    def status_extra(self):
        claims = [d for d in self.CL.iterdir() if d.is_dir() and not d.name.startswith("_")]
        n_cd = sum((d / "DONE").exists() for d in claims)
        inst = sorted(p.name for p in (self.CL / "_alive").iterdir())
        mins = [read_json(J.job_dir(j["id"]) / "metrics.json")["minutes"] for j in self.Q["jobs"].values()
                if j["kind"] == "train" and j["state"] == "done" and (J.job_dir(j["id"]) / "metrics.json").exists()]
        left = sum(j["kind"] == "train" and j["state"] in ("pending", "running") for j in self.Q["jobs"].values())
        est = (f"; about {left * sum(mins) / len(mins) / 60:.1f} h of fits left on this instance "
               f"(mean {sum(mins) / len(mins):.1f} min per fit)") if mins else ""
        return ["", f"Instance {self.wid}: ablations {', '.join(self.variants)}; campaign claims {len(claims)} "
                    f"({n_cd} done) by {', '.join(inst)}{est}"]
