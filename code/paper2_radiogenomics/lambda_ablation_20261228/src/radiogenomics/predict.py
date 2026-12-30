"""Predict the held-out (or external) test scans with the five fold models of one trained setting/variant/seed and
average their probabilities (Experiments). Run once, at the end, after all model choices are fixed.

E1-E5 use their own models; E6 and E7 use the E5 models (no retraining) with the masks listed in experiments.yaml.
Output: work/predictions/<setting>/<variant>/seed<s>_<mask>.csv  (one row per test scan; p0-p2 = fold average,
per-fold probabilities in f<k>_p<c>, attention per region averaged over folds).

Run (DGX):  python -m radiogenomics.predict --setting E2 --variant proposed --seed 0 [--masks expert M1]
"""
import argparse
from pathlib import Path

import pandas as pd
import torch
from torch.utils.data import DataLoader

from .data import ScanSet, collate, patient_labels
from .engine import run_inference, worker_init
from .io_utils import load_yaml, model_config, paths, read_json, require_heldout_unlocked
from .models import build_model
from .splits import scans_for


def test_rows(S, labels):
    parts = []
    for t in S["test"]:
        r = scans_for([t["split"]], [t["cohort"]], paired_only=t.get("paired_only", False))
        parts.append(r[r.patient_id.isin(labels)])
    return pd.concat(parts, ignore_index=True).drop_duplicates("scan_id")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setting", required=True)
    ap.add_argument("--variant", default="proposed")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--masks", nargs="*", help="default: experiments.yaml masks, else the model's eval mask")
    a = ap.parse_args()
    require_heldout_unlocked(f"predict {a.setting} {a.variant} seed {a.seed}")
    P, prep = paths(), load_yaml("preprocessing.yaml")
    E = load_yaml("experiments.yaml")["settings"]
    S = E[a.setting]
    train_setting = S.get("model_from", a.setting)
    cfg = model_config(a.variant)
    cfg["checkpoint"] = P["nnunet"]["checkpoint"]
    masks = a.masks or S.get("masks") or [cfg["masks"]["eval"]]
    labels = patient_labels(P["work"]["patients"])
    rows = test_rows(S, labels)
    n_folds = len(read_json(P["work"]["splits"])["folds"])
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    out_dir = Path(P["work"]["predictions"]) / a.setting / a.variant
    out_dir.mkdir(parents=True, exist_ok=True)
    nets = []
    for k in range(n_folds):
        ck = Path(P["work"]["runs"]) / train_setting / a.variant / f"fold{k}_seed{a.seed}" / "best.pt"
        net = build_model(cfg, P["nnunet"]["model_folder"])
        net.load_state_dict(torch.load(ck, map_location="cpu", weights_only=False)["model"])
        nets.append(net.to(device))
    for m in masks:
        use = rows
        if m == "expert":  # scans without an expert mask cannot be scored with it
            use = rows[rows.expert_mask.fillna("").astype(str).str.len() > 0]
        ds = ScanSet(use, labels, P["work"]["cache"], prep, m, train=False)
        dl = DataLoader(ds, batch_size=4, shuffle=False, num_workers=cfg["train"]["num_workers"], collate_fn=collate,
                        worker_init_fn=worker_init)
        per = [run_inference(net, dl, device) for net in nets]
        base = per[0][["scan_id", "patient_id", "mask_source", "target", "scale"]
                      + [c for c in per[0] if c.startswith("present_")]].copy()
        for c in ("p0", "p1", "p2"):
            base[c] = sum(p[c].to_numpy() for p in per) / len(per)
        for c in [c for c in per[0] if c.startswith("attn_")]:
            base[c] = sum(p[c].to_numpy() for p in per) / len(per)
        for k, p in enumerate(per):
            for c in ("p0", "p1", "p2"):
                base[f"f{k}_{c}"] = p[c].to_numpy()
        man = pd.read_csv(P["work"]["manifest"])[["scan_id", "cohort", "timepoint"]]
        base = base.merge(man, on="scan_id", how="left")
        fn = out_dir / f"seed{a.seed}_{m.replace(':', '')}.csv"
        base.to_csv(fn, index=False)
        print("wrote", fn, len(base), "scans")


if __name__ == "__main__":
    main()
