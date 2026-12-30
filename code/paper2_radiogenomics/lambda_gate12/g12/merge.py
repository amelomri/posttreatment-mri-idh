"""Merged reports from several run folders: the main run and the helper instances (on a helper, g12/worker.py; on the
Mac, mac/results_gate12.sh after copying the folders).

For every training job the run folder with a DONE marker is used. If a job is finished in two folders, the result that
finished first (time written in DONE) is used and the other is listed (pre-registration addendum of 2026-12-01, item
5). Only the small result files are copied (predictions, metrics, audit, training log), never checkpoints. The reports
are then written by g12/evaluate.py exactly as in a single run (same code, same rules), with a section listing where
each run was trained.

  python -m g12.merge --out <dir> --what gate1|gate2|all [--publish <dir>] --roots <run folder> [<run folder> ...]
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .common import KIT, now, read_json, write_json
from . import jobs as J


def collect(roots):
    """job id -> [(finish time, run folder, job folder)], earliest first"""
    found = {}
    for r in map(Path, roots):
        for d in sorted((r / "jobs").glob("train__*")):
            f = d / "DONE"
            if f.exists():
                found.setdefault(d.name, []).append((f.read_text().strip()[:19], r, d))
    for v in found.values():
        v.sort(key=lambda x: x[0])
    return found


def build(roots, out):
    out = Path(out)
    if (out / "jobs").exists():
        shutil.rmtree(out / "jobs")
    (out / "jobs").mkdir(parents=True)
    found = collect(roots)
    used, dups = [], []
    for jid, lst in sorted(found.items()):
        t, r, d = lst[0]
        dst = out / "jobs" / jid
        dst.mkdir()
        for f in d.iterdir():
            if f.is_file() and (f.suffix in (".csv", ".json") or f.name == "DONE"):
                shutil.copyfile(f, dst / f.name)
        used.append((jid, r.name, t))
        dups += [(jid, r2.name, t2, r.name, t) for t2, r2, _ in lst[1:]]
    for r in map(Path, roots):                      # the main run's Stage 4 report and mask QC (small files)
        if (r / "REPORT_STAGE4.md").exists() and not (out / "REPORT_STAGE4.md").exists():
            shutil.copyfile(r / "REPORT_STAGE4.md", out / "REPORT_STAGE4.md")
        if (r / "masks").is_dir():
            (out / "masks").mkdir(exist_ok=True)
            for f in list((r / "masks").glob("qc_*.csv")) + list((r / "masks").glob("DONE_*")):
                shutil.copyfile(f, out / "masks" / f.name)
    states = [(Path(r).name, read_json(Path(r) / "state.json")) for r in roots if (Path(r) / "state.json").exists()]
    hours = sum(s.get("elapsed_hours") or 0 for _, s in states)
    cost = sum(s.get("cost_usd") or 0 for _, s in states)
    summary = (f"{len(states)} instances ({', '.join(sorted({str(s.get('instance_type')) for _, s in states}))}): "
               f"{hours:.2f} instance-hours in total, cost so far about ${cost:.2f} ("
               + "; ".join(f"{n} {s.get('elapsed_hours') or 0:.2f} h" for n, s in states) + f"; state of {now()})")
    write_json(out / "state.json", dict(summary=summary, elapsed_hours=hours, cost_usd=cost, updated=now(),
                                        instance_type=f"{len(states)} instances"))
    expected = [j["id"] for j in J.stage4_jobs() + J.phase2_jobs()]
    missing = [i for i in expected if i not in found]
    by = {}
    for _, rn, _ in used:
        by[rn] = by.get(rn, 0) + 1
    md = [f"## Runs by instance (merged report, {now()})", "",
          f"{len(used)} finished runs from {len(roots)} run folders; {len(missing)} of {len(expected)} expected runs not "
          "finished yet" + (f": {', '.join(missing[:40])}{' ...' if len(missing) > 40 else ''}" if missing else "") + ".", "",
          "| run folder | runs used |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(by.items())]
    md += ["", "Runs finished twice (the first finished result is used; pre-registration addendum, item 5): "
           + ("; ".join(f"{a} in {b} at {c} (not used; used: {d} at {e})" for a, b, c, d, e in dups) if dups else "none")
           + ".", ""]
    (out / "SOURCES.md").write_text("\n".join(md))
    return md, missing


def report(out, what):
    out = Path(out)
    env = dict(os.environ, G12_RUN=str(out), CUDA_VISIBLE_DEVICES="")
    rc = 0
    for w in (["gate1"] if what == "gate1" else ["gate1", "gate2"]):
        r = subprocess.call([sys.executable, "-m", "g12.evaluate", w], cwd=str(KIT), env=env)
        rc = rc or r
        f = out / f"REPORT_{w.upper()}.md"
        if f.exists():
            f.write_text(f.read_text() + "\n" + (out / "SOURCES.md").read_text())
    return rc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--what", choices=["gate1", "gate2", "all"], required=True)
    ap.add_argument("--publish", default=None, help="copy the merged folder here (amel-filesystem), with checksums")
    ap.add_argument("--roots", nargs="+", required=True)
    a = ap.parse_args()
    roots = [r for r in a.roots if Path(r).is_dir()]
    md, missing = build(roots, a.out)
    print("\n".join(md), flush=True)
    rc = report(a.out, a.what)
    if a.publish:
        from .sync import sync
        sync(src=a.out, dst=a.publish)
    print(f"merged reports ({a.what}) written to {a.out}" + (f" and copied to {a.publish}" if a.publish else ""), flush=True)
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
