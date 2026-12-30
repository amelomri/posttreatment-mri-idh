"""Train one deep model (proposed, ablations 1-6, B3, B4) for one setting, training fold and seed (Method 4.6).

The validation fold of the training patients selects the best epoch (train.select_metric, IDH AUC = the primary
endpoint, on the setting's validation cohort);
the held-out set is never touched here (see predict.py). Output: work/runs/<setting>/<variant>/fold<k>_seed<s>/
  config.json (with the code version), log.csv, best.pt, last.pt, val_predictions.csv (best epoch),
  val_all_epochs.csv (every validation: the last-epoch numbers of Phase 1 are not inflated by choosing the epoch)
The validation fold of EVERY training cohort is predicted (E5: also the PDGM scans, for within-cohort AUCs and the
pre/post agreement of Gate 2); the best epoch is chosen on the setting's "val" cohorts only (E5: UCSF-ALPTDG).
(runs with --epochs or --limit, i.e. smoke and timing tests, go to work/runs/smoke/... instead)

Run (DGX):  python -m radiogenomics.train --setting E2 --variant proposed --fold 0 --seed 0 [--epochs 2 --limit 16]
"""
import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader

from .data import BalancedPairSampler, ScanSet, collate, patient_labels, rotate_batch
from .engine import run_inference, seed_everything, to_device, worker_init
from .io_utils import code_hash, load_yaml, model_config, paths
from .losses import agreement, class_weights, idh_targets, partial_ce, seg_loss, supcon
from .metrics import idh_auc, macro_auc
from .models import build_model
from .splits import fold_splits, scans_for


def labelled(rows, labels):
    return rows[rows.patient_id.isin(labels)].reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setting", required=True, choices=["E1", "E2", "E5"])
    ap.add_argument("--variant", default="proposed")
    ap.add_argument("--fold", type=int, required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--epochs", type=int, help="override (smoke test)")
    ap.add_argument("--limit", type=int, default=0, help="use only N training and N validation scans (smoke test)")
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()

    P, prep = paths(), load_yaml("preprocessing.yaml")
    cfg = model_config(a.variant)
    cfg["checkpoint"] = P["nnunet"]["checkpoint"]
    S = load_yaml("experiments.yaml")["settings"][a.setting]
    if S.get("model_from"):
        raise SystemExit(f"{a.setting} uses the models of {S['model_from']} (experiments.yaml model_from): train "
                         f"{S['model_from']} instead")
    T = cfg["train"]
    epochs = a.epochs or T["epochs"]
    # --epochs / --limit (smoke and timing tests) write to runs/smoke/...: a real run (--resume) must never continue
    # from a smoke run's weights, and predict.py only reads the real run folders
    base = Path(P["work"]["runs"]) / ("smoke" if (a.epochs or a.limit) else "")
    run = base / a.setting / a.variant / f"fold{a.fold}_seed{a.seed}"
    run.mkdir(parents=True, exist_ok=True)
    seed_everything(a.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    labels = patient_labels(P["work"]["patients"])
    tr_split, va_split = fold_splits(a.fold)
    tr = labelled(scans_for(tr_split, S["train"]), labels)
    val_cohorts = list(dict.fromkeys(S["val"] + S["train"]))
    va = labelled(scans_for(va_split, val_cohorts), labels)
    if a.limit:
        tr, va = tr.head(a.limit), va.head(a.limit)
    balanced = T.get("sampler", "idh_balanced") == "idh_balanced"
    w = class_weights([labels[p][0] for p in tr.patient_id], balanced_idh=balanced)
    print(f"{a.setting} {a.variant} fold {a.fold} seed {a.seed}: {len(tr)} training scans "
          f"({tr.patient_id.nunique()} patients), {len(va)} validation scans; class weights {w.tolist()}")

    tr_ds = ScanSet(tr, labels, P["work"]["cache"], prep, cfg["masks"]["train"], train=True, aug=cfg["augment"],
                    seed=a.seed)
    va_ds = ScanSet(va, labels, P["work"]["cache"], prep, cfg["masks"]["eval"], train=False, seed=a.seed)
    idh = [0 if labels[p][0] == 0 else 1 for p in tr.patient_id]
    if not balanced:
        raise SystemExit(f"train.sampler {T.get('sampler')!r}: only idh_balanced is implemented")
    sampler = BalancedPairSampler(tr_ds.patients, idh, T["batch_size"], seed=a.seed)
    tr_dl = DataLoader(tr_ds, batch_sampler=sampler, num_workers=T["num_workers"], collate_fn=collate,
                       worker_init_fn=worker_init, pin_memory=True)
    va_dl = DataLoader(va_ds, batch_size=4, shuffle=False, num_workers=T["num_workers"], collate_fn=collate,
                       worker_init_fn=worker_init)

    model = build_model(cfg, P["nnunet"]["model_folder"]).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=T["lr"], weight_decay=T["weight_decay"])
    steps = epochs * max(1, len(sampler))
    warm = T.get("warmup_epochs", 0) * max(1, len(sampler))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    L = cfg["loss"]
    start, best = 0, -np.inf
    if a.resume and (run / "last.pt").exists():
        ck = torch.load(run / "last.pt", map_location="cpu", weights_only=False)
        model.load_state_dict(ck["model"]); opt.load_state_dict(ck["opt"]); sched.load_state_dict(ck["sched"])
        start, best = ck["epoch"] + 1, ck["best"]
    env = dict(code_hash=code_hash(), torch=torch.__version__,
               gpu=torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu")
    (run / "config.json").write_text(json.dumps(dict(args=vars(a), cfg=cfg, n_train=len(tr), n_val=len(va),
                                                     val_cohorts=val_cohorts, select_on=S["val"], env=env), indent=1))
    va_info = va[["scan_id", "cohort", "timepoint"]]
    amp = T.get("amp") == "bf16" and device.type == "cuda"
    for ep in range(start, epochs):
        model.train()
        sampler.set_epoch(ep)
        tr_ds.epoch = ep
        t0, tot, parts = time.time(), 0.0, np.zeros(4)
        for batch in tr_dl:
            b = to_device(batch, device)
            if cfg["augment"].get("rotate_in_batch", False):   # augmentation rotation, batched on the GPU
                b["image"], b["regions"] = rotate_batch(b["image"], b["regions"], b["rot"])
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=amp):
                out = model(b)
            l_cls = partial_ce(out["logits"], b["allowed"], w)
            l_con = supcon(out["z"], idh_targets(b["target"]), L["tau"]) if L["lambda_supcon"] > 0 else None
            l_agr = agreement(out["logits"], batch["patient_id"]) if L["lambda_agree"] > 0 else None
            l_seg = seg_loss(out["seg"], b["regions"]) if "seg" in out else None
            loss = l_cls
            loss = loss + (L["lambda_supcon"] * l_con if l_con is not None else 0)
            loss = loss + (L["lambda_agree"] * l_agr if l_agr is not None else 0)
            loss = loss + (cfg["model"].get("seg_weight", 1.0) * l_seg if l_seg is not None else 0)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), T["grad_clip"])
            opt.step()
            sched.step()
            tot += float(loss)
            parts += [0.0 if x is None else float(x) for x in (l_cls, l_con, l_agr, l_seg)]
        n = max(1, len(sampler))
        row = dict(epoch=ep, loss=tot / n, cls=parts[0] / n, supcon=parts[1] / n, agree=parts[2] / n, seg=parts[3] / n,
                   lr=sched.get_last_lr()[0], sec=time.time() - t0)
        if (ep + 1) % T["val_every"] == 0 or ep == epochs - 1:
            pv = run_inference(model, va_dl, device, amp).merge(va_info, on="scan_id", how="left")
            sel = pv[pv.cohort.isin(S["val"])]                    # best epoch: the setting's validation cohorts
            sm = {"idh_auc": idh_auc, "macro_auc": macro_auc}[T.get("select_metric", "idh_auc")]
            score = sm(sel)
            score = score if np.isfinite(score) else idh_auc(sel)
            row.update(val_macro_auc=macro_auc(sel), val_idh_auc=idh_auc(sel))
            pv.assign(epoch=ep).to_csv(run / "val_all_epochs.csv", mode="a", index=False,
                                       header=not (run / "val_all_epochs.csv").exists())
            if np.isfinite(score) and score > best:
                best = score
                torch.save(dict(model=model.state_dict(), epoch=ep, score=score, cfg=cfg), run / "best.pt")
                pv.to_csv(run / "val_predictions.csv", index=False)
        pd.DataFrame([row]).to_csv(run / "log.csv", mode="a", header=not (run / "log.csv").exists(), index=False)
        torch.save(dict(model=model.state_dict(), opt=opt.state_dict(), sched=sched.state_dict(), epoch=ep, best=best),
                   run / "last.pt")
        print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}, flush=True)
    print(f"done; best validation score {best:.4f}; run folder {run}")


if __name__ == "__main__":
    main()
