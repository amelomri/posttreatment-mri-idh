"""Scheduler dry run of the ablation campaign (Mac, CPU, no data read, no model built, no training, no network).
Uses the REAL kit code (g12.ablation.Ablation: job lists, priorities, commands, claims, blocking of the passes until
the 15 fits of their ablation are done, end condition, FITS_INDEX.csv / summary / STATUS) in a temporary folder; only
the job processes are replaced by fake ones that finish after a set time and write empty result files.
  1. lists the 45 fits and the 6 phase 2 passes with their exact commands (and the rehearsal's 1 fit + 2 passes);
  2. simulates the 3-instance plan (A1 | A2 | A3) and the fallbacks (A1,A3 | A2,A3) and (A1,A2,A3) with a fit = 40 min
     and a pass = 15 min (logged: arm A fit 39.5 min; pass c+d about 25 min per ablation), and checks: every job done
     exactly once in the campaign, never two jobs at once on an instance, each pass started only after the 15 fits of
     its ablation, each pass's models_<ablation>.json = those 15 fits.
Writes <kit>/DRYRUN_ABLATION.md ("DRY RUN PASSED" or "DRY RUN FAILED").
  ~/venvs/gate12/bin/python -I -B dryrun_ablation.py
"""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
PROJECT = KIT.parent
os.environ.update(G12_KIT=str(KIT), G12_PROJECT=str(PROJECT),
                  G12_INPUTS=str(Path.home() / "paper2_ablation_bundle/inputs"))
for k in ("G12_REHEARSAL", "G12_FOLDS", "G12_SEEDS", "G12_EPOCHS", "G12_DETINF_PATIENTS"):
    os.environ.pop(k, None)
sys.path.insert(0, str(KIT))

from g12 import jobs as J  # noqa: E402
from g12 import scheduler as SCH  # noqa: E402
from g12.ablation import Ablation  # noqa: E402

FIT_MIN, PASS_MIN = 40, 15
STEP = 5                          # simulated minutes per scheduler round
CLOCK = [0]                       # simulated minutes
LOG = []                          # (instance, job, start, end)
MD = []
FAIL = []


def check(name, cond, detail=""):
    MD.append(f"| {name} | {'PASS' if cond else 'FAIL'} | {detail} |")
    if not cond:
        FAIL.append(name)


class FakeProc:
    """stands in for a job process: finishes after FIT_MIN / PASS_MIN simulated minutes, writes empty result files"""

    def __init__(self, cmd, stdout=None, **kw):
        self.out = Path(cmd[cmd.index("--out") + 1])
        self.train = "g12.train" in cmd
        self.models = cmd[cmd.index("--models") + 1] if "--models" in cmd else None
        self.start = CLOCK[0]
        self.end = CLOCK[0] + (FIT_MIN if self.train else PASS_MIN)
        self.wid = os.environ["G12_WORKER_ID"]
        self.rc = None
        if stdout:
            stdout.close()

    def poll(self):
        if self.rc is None and CLOCK[0] >= self.end:
            o = self.out
            o.mkdir(parents=True, exist_ok=True)
            if self.train:
                (o / "best.pt").write_bytes(o.name.encode())
                (o / "audit.json").write_text(json.dumps({"violation": False}))
                (o / "oof_predictions.csv").write_text("scan_id,patient_id,p0,p1,p2\n")
                (o / "metrics.json").write_text(json.dumps({"minutes": FIT_MIN, "gpu_peak_gb": 22.9, "best_epoch": 14}))
            else:
                (o / "detinf_predictions.csv").write_text("variant,seed,model_fold,model_job,condition,scan_id,p_mut\n")
                (o / "detinf_summary.json").write_text(json.dumps({"floor_max": 0.0, "conditions": ["expert", "auto"]}))
                (o / "metrics.json").write_text(json.dumps({"minutes": PASS_MIN}))
                (o / "models_used.json").write_text(Path(self.models).read_text())
            (o / "DONE").write_text("dry run\n")
            LOG.append((self.wid, o.name, self.start, CLOCK[0]))
            self.rc = 0
        return self.rc

    def kill(self):
        self.rc = -9

    def wait(self, timeout=None):
        return self.rc


SCH.subprocess.Popen = FakeProc          # the only replacement: no process is ever started


def env_for(root, wid, campaign_claims):
    return dict(G12_RUN=str(root / wid / "local"), G12_PERSIST=str(root / wid / "persist"), G12_WORKER_ID=wid,
                G12_CLAIMS=str(campaign_claims))


def make(root, wid, variants, claims):
    os.environ.update(env_for(root, wid, claims), G12_ABL_VARIANTS=variants)
    os.environ.pop("G12_PRIMARY", None)
    s = Ablation(argparse.Namespace(no_gpu=True, poll=0))
    s.procs = {}                          # one process table per simulated instance
    s.set_memory({"region_token": {"peak_gb": 22.93}})
    s.last_beat = 0
    specs = []
    for i, v in enumerate(s.variants):
        specs += J.fit_jobs(v, 10 * i + 1) + J.detinf_jobs(v, 10 * i + 2)
    s.add(specs)
    s.ENV = env_for(root, wid, claims)
    s.ENV["G12_ABL_VARIANTS"] = variants
    return s


def use(s):
    os.environ.update(s.ENV)


def listing():
    root = Path(tempfile.mkdtemp(prefix="abl_dryrun_list_"))
    s = make(root, "LIST", "A1,A2,A3", root / "claims")
    use(s)
    P = s.pending()
    fits = [j for j in P if j["kind"] == "train"]
    posts = [j for j in P if j["kind"] == "post"]
    check("45 training jobs (3 ablations x 5 outer folds x seeds 0-2)", len(fits) == 45 and
          len({(j["variant"], j["fold"], j["seed"]) for j in fits}) == 45 and
          {j["fold"] for j in fits} == set(range(5)) and {j["seed"] for j in fits} == {0, 1, 2}, f"{len(fits)} fits")
    check("6 phase 2 passes (3 ablations x {Stage 4 out-of-fold, independent nnU-Net} masks)",
          len(posts) == 6 and {(j["variant"], j["scope"]) for j in posts} ==
          {(v, sc) for v in s.C["ablations"] for sc in ("eligible", "independent")}, f"{len(posts)} passes")
    out = ["## 1. Job list (one instance doing A1, A2, A3 in this order: the 1-instance fallback)", "",
           "| # | job | priority | command (paths shortened) |", "|---|---|---|---|"]
    for n, j in enumerate(P, 1):
        c = " ".join(s.cmd(j)[1:]).replace(str(root / "LIST" / "local"), "<run>").replace(str(root / "LIST"), "<run>")
        out.append(f"| {n} | {j['id']} | {j['priority']} | `{c}` |")
    ep = [x for x in s.cmd(fits[0]) if x == "--epochs"]
    check("no --epochs override outside the rehearsal (150 epochs of the configuration)", not ep)
    # rehearsal job list
    os.environ.update(G12_REHEARSAL="1", G12_FOLDS="0", G12_SEEDS="0", G12_EPOCHS="2")
    r2 = Path(tempfile.mkdtemp(prefix="abl_dryrun_reh_"))
    s2 = make(r2, "REH", "A2,A3", r2 / "claims")
    use(s2)
    P2 = s2.pending()
    c2 = [" ".join(s2.cmd(j)[1:]).replace(str(r2 / "REH" / "local"), "<run>") for j in P2]
    check("rehearsal: first ablation only, 1 fit (fold 0, seed 0, --epochs 2) + its 2 passes",
          [j["id"] for j in P2] == ["train__abl2_no_absent_token__true__f0_s0",
                                    "post__detinf-eligible-abl2_no_absent_token",
                                    "post__detinf-independent-abl2_no_absent_token"] and "--epochs 2" in c2[0],
          "; ".join(j["id"] for j in P2))
    for k in ("G12_REHEARSAL", "G12_FOLDS", "G12_SEEDS", "G12_EPOCHS"):
        os.environ.pop(k, None)
    out += ["", "Rehearsal (G12_REHEARSAL=1 G12_FOLDS=0 G12_SEEDS=0 G12_EPOCHS=2, first ablation of the instance; "
            "example A2):", ""] + [f"- `{c}`" for c in c2]
    return out


def simulate(plan):
    """plan: list of G12_ABL_VARIANTS strings, one per instance"""
    LOG.clear()
    CLOCK[0] = 0
    root = Path(tempfile.mkdtemp(prefix="abl_dryrun_sim_"))
    claims = root / "claims"
    I = [make(root, f"I{n + 1}_{v.replace(',', '')}", v, claims) for n, v in enumerate(plan)]
    ended = {}
    while len(ended) < len(I) and CLOCK[0] < 60 * 48:
        CLOCK[0] += STEP
        for s in I:
            if s.wid in ended:
                continue
            use(s)
            s.last_beat = 0
            s.reap()
            if s.check_limits():
                raise RuntimeError("limit reached in the dry run")
            if s.nothing_left():
                s.finish("ok")
                ended[s.wid] = CLOCK[0]
                continue
            s.schedule()
            s.status()
    # ---- checks
    every = [j["id"] for v in ("abl1_no_region_tokens", "abl2_no_absent_token", "abl3_tokens_no_transformer")
             for j in J.fit_jobs(v, 0) + J.detinf_jobs(v, 0)]
    runs = {}
    for wid, job, a, b in LOG:
        runs.setdefault(job, []).append((wid, a, b))
    ok_once = all(len(runs.get(j, [])) == 1 for j in every) and set(runs) == set(every)
    overlap = False
    for s in I:
        iv = sorted((a, b) for w, _, a, b in LOG if w == s.wid)
        overlap |= any(iv[k + 1][0] < iv[k][1] for k in range(len(iv) - 1))
    order_ok, models_ok = True, True
    for v in ("abl1_no_region_tokens", "abl2_no_absent_token", "abl3_tokens_no_transformer"):
        last_fit = max(runs[f["id"]][0][2] for f in J.fit_jobs(v, 0))
        for p in J.detinf_jobs(v, 0):
            wid, a, b = runs[p["id"]][0]
            order_ok &= a >= last_fit
            s = next(x for x in I if x.wid == wid)
            M = json.loads((Path(s.ENV["G12_RUN"]) / "jobs" / p["id"] / "models_used.json").read_text())[v]
            models_ok &= len(M) == 15 and all(Path(d, "DONE").exists() and Path(d).name ==
                                              f"train__{v}__true__f{k.split('_')[0][1:]}_s{k.split('_s')[1]}"
                                              for k, d in M.items())
    idx_ok = all((Path(s.ENV["G12_RUN"]) / "FITS_INDEX.csv").exists() and
                 (Path(s.ENV["G12_RUN"]) / "ABLATION_RUN_SUMMARY.md").exists() for s in I)
    name = " | ".join(plan)
    check(f"plan [{name}]: every fit and pass done exactly once in the campaign (51 jobs)", ok_once,
          f"{len(runs)} distinct jobs run")
    check(f"plan [{name}]: never two jobs at once on one instance (one fit per GPU)", not overlap)
    check(f"plan [{name}]: every pass starts after the 15 fits of its ablation", order_ok)
    check(f"plan [{name}]: each pass's model list = the 15 fits of its ablation (wherever they ran)", models_ok)
    check(f"plan [{name}]: FITS_INDEX.csv + ABLATION_RUN_SUMMARY.md written on every instance", idx_ok)
    rows = [f"### Plan: {len(plan)} instance(s): {name}", "",
            "| instance | fits run | passes run | ends after (h, queue only) |", "|---|---|---|---|"]
    for s in I:
        mine = [j for w, j, _, _ in LOG if w == s.wid]
        rows.append(f"| {s.wid} | {sum(j.startswith('train') for j in mine)} | "
                    f"{', '.join(j.replace('post__detinf-', '') for j in mine if j.startswith('post'))} | "
                    f"{ended.get(s.wid, float('nan')) / 60:.1f} |")
    return rows + [""], max(ended.values()) / 60


def main():
    t0 = time.time()
    MD.extend(["| check | result | detail |", "|---|---|---|"])
    lst = listing()
    sims, ends = [], {}
    for plan in (["A1", "A2", "A3"], ["A1,A3", "A2,A3"], ["A1,A2,A3"]):
        rows, h = simulate(plan)
        sims += rows
        ends[" | ".join(plan)] = h
    ok = not FAIL
    head = [f"# Scheduler dry run of the ablation campaign ({time.strftime('%F %T')})", "",
            "Real kit code (g12/ablation.py, scheduler, claims) in a temporary folder; job processes replaced by fake "
            f"ones (fit {FIT_MIN} min, pass {PASS_MIN} min, simulated clock). No data read, no model, no training.", "",
            f"**{'DRY RUN PASSED' if ok else 'DRY RUN FAILED: ' + '; '.join(FAIL)}**", ""]
    tl = ["## 2. Simulated plans (queue only; add about 15-20 min per instance for set-up, phase 0 and the rehearsal)",
          ""] + sims + ["Queue end (h): " + "; ".join(f"[{k}] {v:.1f}" for k, v in ends.items()), ""]
    (KIT / "DRYRUN_ABLATION.md").write_text("\n".join(head + MD + [""] + tl + lst) + "\n")
    print("\n".join(head + MD))
    print("Queue end (h):", ends, f"({time.time() - t0:.0f} s)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
