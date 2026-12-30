"""Review preparation (28 Dec 2026), Part A: per-run training facts of RT-Transformer + age (armA), the imaging-only
variant and, for reference, the segmentation-robust model, read from the saved job folders (config.json, metrics.json,
log.csv). Nothing is run or trained. "concurrent_jobs_at_midpoint" counts other training jobs whose start-end interval
(finished minus minutes, instance clock) covers this job's midpoint, i.e. jobs sharing the same GPU.
Run: ~/venvs/gate0/bin/python -I -B a_training_runs.py <out_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

H = Path.home()
ROOTS = {"gate12 (Gates 1-2)": [H / "paper2_gate12_results/MERGED/jobs"],
         "stage6": [H / "paper2_stage6_results/stage6_20261202_2025/run/jobs",
                    H / "paper2_stage6_results/helpers/runs/stage6_20261202_2025_w1/jobs",
                    H / "paper2_stage6_results/helpers/runs/stage6_20261202_2025_w2/jobs"]}
KEEP = ("armA", "imaging_only", "robust")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main(out):
    rows = []
    for stage, roots in ROOTS.items():
        for r in roots:
            for d in sorted(r.glob("train__*__true__f*_s*")):
                c = json.loads((d / "config.json").read_text())
                m = json.loads((d / "metrics.json").read_text())
                L = pd.read_csv(d / "log.csv")
                end = pd.Timestamp(m["finished"])
                rows.append(dict(stage=stage, job=d.name, variant=c["args"]["variant"], fold=c["args"]["fold"],
                                 seed=c["args"]["seed"], gpu=c.get("gpu"), torch=c.get("torch"),
                                 amp=c["cfg"]["train"]["amp"], batch_size=c["cfg"]["train"]["batch_size"],
                                 epochs=m["epochs"], best_epoch=m["best_epoch"], gpu_peak_gb=m["gpu_peak_gb"],
                                 minutes=m["minutes"], epoch0_sec=L.sec.iloc[0],
                                 median_epoch_sec=L.sec.iloc[1:].median(), sum_epoch_min=L.sec.sum() / 60,
                                 n_train_scans=c["n_train_scans"], n_inner_scans=c["n_inner_scans"],
                                 start=end - pd.Timedelta(minutes=m["minutes"]), end=end,
                                 region_tokens=c["cfg"]["model"]["region_tokens"],
                                 absent_token=c["cfg"]["model"]["absent_token"],
                                 age_input=c["cfg"]["model"]["age_input"],
                                 metrics_sha256=sha(d / "metrics.json"), log_sha256=sha(d / "log.csv"),
                                 source=str(d).replace(str(H), "~")))
    D = pd.DataFrame(rows)
    # instance of each job = the scheduler.log that records its start (main run or helper instance)
    inst, running = {}, {}
    for stage, base in (("gate12 (Gates 1-2)", H / "paper2_gate12_results"), ("stage6", H / "paper2_stage6_results")):
        for f in sorted(base.rglob("scheduler.log")):
            if "/live/" in str(f):
                continue
            for ln in f.read_text().splitlines():
                if " start train__" in ln and " running)" in ln:
                    j = ln.split(" start ")[1].split(" ")[0]
                    inst[(stage, j)] = str(f.parent.parent).replace(str(H), "~")
                    running[(stage, j)] = int(ln.rsplit(", ", 1)[1].split(" ")[0])
    D["instance_log"] = [inst.get((r.stage, r.job), "NOT FOUND") for r in D.itertuples()]
    D["running_at_start"] = [running.get((r.stage, r.job)) for r in D.itertuples()]
    conc = []
    for r in D.itertuples():
        mid = r.start + (r.end - r.start) / 2
        same = D[(D.instance_log == r.instance_log) & (D.job != r.job) & (D.start <= mid) & (D.end >= mid)]
        conc.append(";".join(sorted(same.variant)))
    D["concurrent_jobs_at_midpoint"] = conc
    D["overhead_min"] = D.minutes - D.sum_epoch_min
    D = D[D.variant.isin(KEEP)].drop(columns=["start", "end"])
    D.to_csv(Path(out) / "partA_training_runs.csv", index=False, float_format="%.4f")
    g = D.groupby("variant").agg(fits=("job", "size"), gpu=("gpu", "first"), peak_gb_min=("gpu_peak_gb", "min"),
                                 peak_gb_max=("gpu_peak_gb", "max"), min_median=("minutes", "median"),
                                 min_min=("minutes", "min"), min_max=("minutes", "max"), min_total=("minutes", "sum"),
                                 epoch0=("epoch0_sec", "median"), epoch_sec=("median_epoch_sec", "median"),
                                 overhead=("overhead_min", "median"),
                                 shared=("concurrent_jobs_at_midpoint", lambda s: int((s != "").sum())))
    g["gpu_hours_total"] = g.min_total / 60
    print(g.round(2).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
