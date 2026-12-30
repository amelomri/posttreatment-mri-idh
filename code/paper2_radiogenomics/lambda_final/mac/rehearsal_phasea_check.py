"""REHEARSAL, part 2a: checks of the Mac Phase A run of rehearsal_phasea.sh (development stand-ins). Exit 1 on any
failure. Writes <root>/REHEARSAL_PHASE_A.md.
  ~/venvs/gate12/bin/python -I rehearsal_phasea_check.py --root ~/paper2_final_rehearsal/part2a --run REH"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pandas as pd


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def sums_ok(d, name="SHA256SUMS"):
    bad = 0
    for ln in (Path(d) / name).read_text().splitlines():
        h, f = ln.split(None, 1)
        bad += sha(Path(d) / f.strip()) != h
    return bad == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--run", required=True)
    a = ap.parse_args()
    R = Path(a.root).expanduser()
    B = R / "fs/paper2/final/L2"
    SH = B / f"shared_{a.run}"
    sys.path[:0] = [str(B / "code/kit"), str(B / "code/amend_kit"), str(B / "code/paper2_radiogenomics/src")]
    os.environ.update(FIN_INPUTS=str(B / "inputs"), FIN_SHARED=str(SH), FIN_REHEARSAL="1", FIN_KIT=str(B / "code/kit"),
                      G12_KIT=str(B / "code/amend_kit"), G12_PROJECT=str(B / "code/paper2_radiogenomics"))
    from fin.jobs import all_jobs, model_jobs
    from fin.common import cfg
    res = []

    def check(name, ok, detail=""):
        res.append((name, bool(ok), str(detail)))

    plan = [j for j, _, _ in all_jobs()]
    CL = SH / "claims"
    check("plan", len(plan) > 0, f"{len(plan)} jobs: " + ", ".join(sorted({j.split('__')[0] for j in plan})))
    done = [j for j in plan if (CL / j / "DONE").exists()]
    check("every job DONE (no skipped job)", len(done) == len(plan), f"{len(done)}/{len(plan)}")
    check("no FAILED claim, no STOP", not list(CL.glob("*/FAILED")) and not (CL / "STOP").exists())
    stale = list(CL.glob("_stale_*")) + list((SH / "jobs").glob("_stale_*")) + list((SH / "jobs").glob(".*"))
    check("no stale claim or job folder, no leftover temporary copy", not stale, [s.name for s in stale][:5])
    starts = {}
    for w in ("main", "w1"):
        f = R / f"local_{w}/logs/runner.log"
        for ln in (f.read_text().splitlines() if f.exists() else []):
            m = re.search(r"\] started (\S+)$", ln)
            if m:
                starts.setdefault(m.group(1), []).append(w)
    dup = {j: w for j, w in starts.items() if len(w) != 1}
    never = sorted(set(plan) - set(starts))
    check("every job started exactly once over both workers (no duplicated job)", not dup and not never,
          f"duplicated {dup}; never started {never[:5]}")
    by = pd.Series({j: w[0] for j, w in starts.items()}).value_counts().to_dict()
    check("both workers ran jobs", len(by) == 2, by)
    own = {j: (CL / j / "owner").read_text().split()[0] for j in plan}
    check("claim owner = worker that ran the job", all(own[j] == starts[j][0] for j in plan if j in starts))
    nj = 0
    for j in plan:
        if j == "gather":
            continue
        d = SH / "jobs" / j
        nj += d.exists() and (d / "DONE").exists() and sums_ok(d)
    check("job folders on the filesystem, checksums verified", nj == len(plan) - 1, f"{nj}/{len(plan) - 1}")
    P = SH / "PHASE_A"
    check("PHASE_A DONE, SHA256SUMS verified", (P / "DONE").exists() and sums_ok(P))
    C = pd.read_csv(P / "conditions.csv")
    D = pd.read_csv(P / "deep_predictions.csv")
    mt = cfg()["multitask"]["variant"]
    n_mt = int(((C.set == "alptdg_heldout") & (C.condition == "expert") & (C.visit == 1)).sum())
    want = 60 * len(C) + 15 * n_mt
    check("deep predictions: 60 fold models x every condition + 15 multi-task x held-out expert visit 1",
          len(D) == want and D.groupby(["variant", "scan_id"]).size().eq(15).all(), f"{len(D)} rows (expected {want})")
    F = pd.read_csv(P / "deep_floor.csv")
    check("repeat floor (12 rows per model, reverse order) reproducible", F.abs_diff.max() <= cfg()["floor_tolerance"],
          f"n {len(F)}, max |diff| {F.abs_diff.max():.3g}")
    Rd = pd.read_csv(P / "radiomics_conditions.csv")
    rw = C[~((C.set == "alptdg_heldout") & (C.condition == "expert")) & (C.set != "pdgm_pair")]
    check("radiomics: every expected condition extracted, nothing else", set(Rd.scan_id) == set(rw.scan_id),
          f"{len(Rd)} rows, expected {len(rw)}; columns {Rd.shape[1] - 1}")
    Q = pd.read_csv(P / "mask_qc.csv")
    S = pd.read_csv(B / "inputs/final_scans.csv", dtype={"eligible_source": str})
    nm = int((S.set != "pdgm_pair").sum() + (S.eligible_source.fillna("") != "").sum())
    check("mask QC rows (auto for eligible + indep for every non-pair examination)", len(Q) == nm, f"{len(Q)} (expected {nm})")
    lw = ("idh", "codel", "1p19q", "mgmt", "diagnosis", "grade", "subtype", "survival")
    bad = [f"{f.name}:{c}" for f in P.glob("*.csv") for c in pd.read_csv(f, nrows=0).columns if any(w in c.lower() for w in lw)]
    check("no label-like column in PHASE_A", not bad, bad[:5])
    for w in ("main", "w1"):
        Rw = B / "runs" / f"{a.run}_{w}"
        r = json.loads((Rw / "A0/a0_result.json").read_text())
        check(f"A0 {w} passed", r["passed"], "; ".join(f"{k}: {'PASS' if v['passed'] else 'FAIL'}" for k, v in r["steps"].items()))
        rd = (Rw / "RUN_DONE").read_text()
        check(f"{w}: RUN_DONE exit 0, END, dry termination, final copy verified", "exit_code=0" in rd and (Rw / "END").exists()
              and "DRY RUN" in (Rw / "TERMINATION.txt").read_text() and sums_ok(Rw), rd.strip())
    # filesystem check: a planted held-out token must be caught; a recorded file must pass as allowed
    from fin import fscheck
    T = R / "fs_test"
    shutil.rmtree(T, ignore_errors=True)
    (T / "paper2/somewhere").mkdir(parents=True)
    tok = json.loads((B / "inputs/id_tokens.json").read_text())["exact"][0]
    (T / "paper2/somewhere/leak.csv").write_text(f"scan_id,p\n{tok},0.5\n")
    shutil.copy2(B / "inputs/splits_v2.json", T / "paper2/somewhere/splits_v2.json")
    (T / "out").mkdir()
    r, b = fscheck.run(T / "out", a.run, root=T / "paper2")
    flagged = pd.read_csv(T / "out/a0_fs_check.csv")
    check("filesystem check catches a planted held-out identifier (and passes the recorded split)",
          not r["passed"] and r["not_allowed"] == 1 and list(b.path) == ["somewhere/leak.csv"]
          and (flagged.status.str.startswith("allowed")).sum() == 1, f"flagged {r['flagged']}, not allowed {r['not_allowed']}")
    shutil.rmtree(T)
    ok = all(x[1] for x in res)
    md = ["# Rehearsal, part 2a: Phase A on the Mac (development stand-ins, two workers)", "",
          "| check | result | detail |", "|---|---|---|"]
    md += [f"| {n} | {'PASS' if o else 'FAIL'} | {d[:300]} |" for n, o, d in res]
    md += ["", f"**{'ALL PASSED' if ok else 'FAILED: STOP'}**"]
    (R / "REHEARSAL_PHASE_A.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
