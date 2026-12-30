"""A100 time and cost estimate of the Gate 1/2 run from the training FLOPs of each architecture (counted with
torch.utils.flop_counter on the meta device: no computation) and an assumed effective A100 throughput. The real
runtime is measured on the A100 in Stage 4 (2 folds) and the scheduler re-estimates every 10 min.

  ~/venvs/gate12/bin/python estimate_gate12.py [--price 1.29]
"""
import argparse
import os
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
os.environ.setdefault("G12_KIT", str(KIT))
sys.path.insert(0, str(KIT))


def flops():
    import torch
    from torch.utils.flop_counter import FlopCounterMode
    from g12.common import variant_config
    from g12.dataset import model_folder
    from g12.envcheck import fake_batch
    from radiogenomics.models import build_model
    out = {}
    for v in ("armA", "resnet18", "multitask"):
        m = build_model(variant_config(v), model_folder()).to("meta")
        with FlopCounterMode(display=False) as fc:
            o = m(fake_batch(1, "meta"))
            (o["logits"].sum() + (o["seg"].float().mean() if "seg" in o else 0)).backward()
        out[v] = fc.get_total_flops() / 1e12
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--price", type=float, nargs="+", default=[1.29, 1.79, 2.49])
    a = ap.parse_args()
    from g12.common import cfg, variant_config
    C = cfg()
    F = flops()
    T = variant_config("armA")["train"]
    # samples per job: 80% of ~151 training patients x 2 examinations, IDH-balanced batches of 8 -> 31 batches
    per_epoch = 31 * T["batch_size"]
    val = 1.02                                   # inner validation every 5 epochs (forward only), ~2%
    n_rt = 2 + sum(len(g["seeds"]) * C["n_folds"] for g in C["phase2"] if g["variant"] in
                   ("armA", "armB", "armC", "armD", "imaging_only"))
    n_rn = sum(len(g["seeds"]) * C["n_folds"] for g in C["phase2"] if g["variant"] == "resnet18")
    n_mt = sum(len(g["seeds"]) * C["n_folds"] for g in C["phase2"] if g["variant"] == "multitask")
    samples = per_epoch * T["epochs"] * val
    tot = {"region-token (Stage 4, A, B, C, D, imaging only)": (n_rt, F["armA"]), "ResNet-18": (n_rn, F["resnet18"]),
           "multi-task": (n_mt, F["multitask"])}
    print(f"training FLOPs per sample (forward + backward, 128^3, TFLOP): " +
          ", ".join(f"{k} {v:.2f}" for k, v in F.items()))
    print(f"samples per run: {per_epoch} x {T['epochs']} epochs (+2% validation) = {samples:,.0f}")
    pflop = 0
    for k, (n, f) in tot.items():
        print(f"  {k}: {n} runs x {f * samples / 1e3:,.1f} PFLOP")
        pflop += n * f * samples / 1e3
    pflop_nomt = pflop - n_mt * F["multitask"] * samples / 1e3
    over = 0.5 + 0.25                             # phase 0 (~25 min) + Stage 4 start / tail (~20 min)
    print(f"total: {pflop:,.0f} PFLOP ({pflop_nomt:,.0f} without the multi-task model)")
    print("| effective A100 throughput | hours (all) | hours (without multi-task) | " +
          " | ".join(f"cost at ${p}/h (all)" for p in a.price) + " |")
    print("|---|---|---|" + "---|" * len(a.price))
    for eff in (30, 40, 50, 60):
        h = pflop * 1e3 / eff / 3600 + over
        h2 = pflop_nomt * 1e3 / eff / 3600 + over
        print(f"| {eff} TFLOP/s | {h:.0f} | {h2:.0f} | " + " | ".join(f"${min(h, 36) * p:.0f}" for p in a.price) + " |")


if __name__ == "__main__":
    main()
