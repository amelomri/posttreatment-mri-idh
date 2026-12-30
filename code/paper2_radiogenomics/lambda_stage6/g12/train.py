"""One deep-model training job: variant x outer fold x seed x labels (true | shuffled).

Separation rule: the outer fold k is never seen during training. Training patients = the other four folds; 20% of
them (stratified by IDH, fixed per outer fold, the same for every variant and seed) form the inner validation set that
chooses the best epoch (highest IDH AUROC); the model is trained on the remaining 80%. After the last epoch the
best-epoch checkpoint predicts the outer fold once (both examinations of every outer patient). audit.json records the
patient sets; any overlap with the outer fold is a FATAL failure (exit 70).

Restartable: last.pt is written after every epoch (atomic) and a restarted job continues from it; DONE marks a
finished job (a finished job is skipped). Out of GPU memory: exit 75 (the scheduler re-queues the job).

  python -m g12.train --variant armA --fold 0 --seed 0 --labels true --out <job folder> [--epochs 2] [--workers 6]
"""
import argparse
import math
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .common import EXIT_FATAL, EXIT_OOM, FatalError, cfg, now, read_json, rehearsal, variant_config, write_json
from . import inputs


LOSS_PARTS = ("cls", "supcon", "agree", "infonce", "seg")


def idh_auc_df(df):
    from sklearn.metrics import roc_auc_score
    d = df[df.target >= -1]
    y = (d.target != 0).astype(int).to_numpy()
    if len(set(y)) < 2:
        return float("nan")
    return float(roc_auc_score(y, (d.p1 + d.p2).to_numpy()))


def inner_split(train_patients, ybin, fold):
    """stratified 20% of the training patients, fixed per outer fold"""
    C = cfg()["inner_validation"]
    rng = np.random.default_rng(C["seed_base"] + fold)
    val = []
    for cls in (0, 1):
        g = sorted(p for p in train_patients if ybin[p] == cls)
        n = max(1, int(round(C["fraction"] * len(g)))) if g else 0
        val += list(rng.choice(g, n, replace=False)) if n else []
    return sorted(set(train_patients) - set(val)), sorted(val)


def device():
    d = os.environ.get("G12_DEVICE")
    if d:
        return torch.device(d)
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def make_loss(cfg_, out, b, batch, weights):
    from radiogenomics.losses import agreement, idh_targets, partial_ce, seg_loss, supcon
    L = cfg_["loss"]
    l_cls = partial_ce(out["logits"], b["allowed"], weights)
    parts = {"cls": l_cls}
    loss = l_cls
    if L.get("lambda_supcon", 0) > 0:
        parts["supcon"] = supcon(out["z"], idh_targets(b["target"]), L["tau"])
        loss = loss + L["lambda_supcon"] * parts["supcon"]
    if L.get("lambda_agree", 0) > 0:
        parts["agree"] = agreement(out["logits"], batch["patient_id"])
        loss = loss + L["lambda_agree"] * parts["agree"]
    if L.get("lambda_infonce", 0) > 0:            # arm D: patient-level InfoNCE = SupCon with the patient as class
        ids = {p: i for i, p in enumerate(sorted(set(batch["patient_id"])))}
        pat = torch.tensor([ids[p] for p in batch["patient_id"]], device=out["logits"].device)
        parts["infonce"] = supcon(out["z"], pat, cfg()["infonce_tau"])
        loss = loss + L["lambda_infonce"] * parts["infonce"]
    if "seg" in out:
        parts["seg"] = seg_loss(out["seg"], b["regions"])
        loss = loss + cfg_["model"].get("seg_weight", 1.0) * parts["seg"]
    return loss, {k: float(v) for k, v in parts.items()}


def save_atomic(obj, path):
    tmp = Path(str(path) + ".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def run(a):
    from torch.utils.data import DataLoader
    from radiogenomics.data import BalancedPairSampler, collate, rotate_batch
    from radiogenomics.engine import run_inference, seed_everything, to_device, worker_init
    from radiogenomics.losses import class_weights
    from radiogenomics.models import build_model
    from .dataset import FastSet, model_folder

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "DONE").exists():
        print("already done:", out)
        return
    if rehearsal():                     # fault injection (rehearsal only): out of memory once, or a failing job
        if os.environ.get("G12_FAKE_OOM") and os.environ["G12_FAKE_OOM"] in out.name and not (out / ".fake_oom").exists():
            (out / ".fake_oom").write_text(now())
            print("REHEARSAL: simulated CUDA out of memory", flush=True)
            sys.exit(EXIT_OOM)
        if os.environ.get("G12_FAKE_HANG") and os.environ["G12_FAKE_HANG"] in out.name:
            print("REHEARSAL: simulated hang (no progress)", flush=True)
            time.sleep(10 ** 6)
        if os.environ.get("G12_FAKE_FAIL") and os.environ["G12_FAKE_FAIL"] in out.name:
            raise RuntimeError("REHEARSAL: simulated job failure")
    vc = variant_config(a.variant)
    T = vc["train"]
    epochs = a.epochs or T["epochs"]
    if a.epochs and not rehearsal() and a.epochs != T["epochs"]:
        raise FatalError("--epochs differs from the pre-registered number outside a rehearsal")
    seed_everything(a.seed)
    dev = device()
    if dev.type == "cuda":              # fixed 128^3 input: cuDNN autotuning; TF32 for any fp32 matmul / conv
        torch.backends.cudnn.benchmark = True
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

    scans = inputs.scans()
    lab = inputs.labels(a.labels, a.perm_seed)
    ybin = inputs.idh_binary(lab)
    scans = scans[scans.patient_id.isin(lab)]
    outer = sorted(set(scans[scans.fold == a.fold].patient_id))
    training = sorted(set(scans[scans.fold != a.fold].patient_id))
    tr_p, va_p = inner_split(training, ybin, a.fold)
    # ---- separation audit (fatal on any overlap)
    audit = dict(job=out.name, variant=a.variant, fold=a.fold, seed=a.seed, labels=a.labels, perm_seed=a.perm_seed,
                 outer_patients=outer, train_patients=tr_p, inner_val_patients=va_p,
                 train_in_outer=sorted(set(tr_p) & set(outer)), inner_in_outer=sorted(set(va_p) & set(outer)),
                 train_in_inner=sorted(set(tr_p) & set(va_p)), written=now())
    audit["violation"] = bool(audit["train_in_outer"] or audit["inner_in_outer"] or audit["train_in_inner"])
    write_json(out / "audit.json", audit)
    if audit["violation"]:
        raise FatalError(f"separation violation in {out.name}: {audit['train_in_outer'] + audit['inner_in_outer']}")
    if len({ybin[p] for p in va_p}) < 2 or len({ybin[p] for p in tr_p}) < 2:
        raise FatalError(f"{out.name}: inner validation or training set lacks a class")

    tr = scans[scans.patient_id.isin(tr_p)].reset_index(drop=True)
    va = scans[scans.patient_id.isin(va_p)].reset_index(drop=True)
    w = class_weights([lab[p][0] for p in tr.patient_id], balanced_idh=True)
    nw = a.workers
    if vc["masks"]["train"] == "sample":     # segmentation-robust variant: masks drawn per item (data.ScanSet)
        from radiogenomics.data import ScanSet
        from .dataset import _prep, robust_dir
        miss = [s for s in tr.scan_id if not (robust_dir() / f"{s}.npz").exists()]
        if miss:
            raise FatalError(f"{len(miss)} training examinations have no robust cache (e.g. {miss[:3]})")
        tr_ds = ScanSet(tr, lab, str(robust_dir()), _prep(), "sample", train=True, aug=vc["augment"], seed=a.seed)
    else:
        tr_ds = FastSet(tr, lab, train=True, aug=vc["augment"], seed=a.seed)
    va_ds = FastSet(va, lab, train=False, seed=a.seed)
    sampler = BalancedPairSampler(tr_ds.patients, [ybin[p] for p in tr.patient_id], T["batch_size"], seed=a.seed)
    pin = dev.type == "cuda"
    ctx = "spawn" if nw > 0 else None             # fresh worker processes on Linux too (as in the Mac rehearsal)
    tr_dl = DataLoader(tr_ds, batch_sampler=sampler, num_workers=nw, collate_fn=collate, worker_init_fn=worker_init,
                       pin_memory=pin, persistent_workers=nw > 0, multiprocessing_context=ctx)
    va_dl = DataLoader(va_ds, batch_size=4, shuffle=False, num_workers=nw, collate_fn=collate,
                       worker_init_fn=worker_init, persistent_workers=nw > 0, multiprocessing_context=ctx)
    model = build_model(vc, model_folder()).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=T["lr"], weight_decay=T["weight_decay"])
    steps = epochs * max(1, len(sampler))
    warm = T.get("warmup_epochs", 0) * max(1, len(sampler))
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    start, best, best_ep = 0, -np.inf, -1
    if (out / "last.pt").exists():
        ck = torch.load(out / "last.pt", map_location="cpu", weights_only=False)
        model.load_state_dict(ck["model"]); opt.load_state_dict(ck["opt"]); sched.load_state_dict(ck["sched"])
        start, best, best_ep = ck["epoch"] + 1, ck["best"], ck.get("best_epoch", -1)
        print(f"resumed from epoch {ck['epoch']} (best {best:.4f} at epoch {best_ep})", flush=True)
    write_json(out / "config.json", dict(args=vars(a), cfg=vc, epochs=epochs, n_train_scans=len(tr),
                                         n_inner_scans=len(va), device=str(dev), torch=torch.__version__,
                                         gpu=torch.cuda.get_device_name(0) if dev.type == "cuda" else str(dev)))
    amp = T.get("amp") == "bf16" and dev.type == "cuda"
    va_info = va[["scan_id", "timepoint", "visit"]]
    t_job = time.time()
    for ep in range(start, epochs):
        model.train()
        sampler.set_epoch(ep)
        tr_ds.epoch = ep
        t0, tot, acc, n_exp, n_all = time.time(), 0.0, {}, 0, 0
        for batch in tr_dl:
            n_exp += sum(m == "expert" for m in batch["mask_source"])
            n_all += len(batch["mask_source"])
            b = to_device(batch, dev)
            if vc["augment"].get("rotate_in_batch", False):
                b["image"], b["regions"] = rotate_batch(b["image"], b["regions"], b["rot"])
            with torch.autocast("cuda", dtype=torch.bfloat16, enabled=amp):
                o = model(b)
            loss, parts = make_loss(vc, o, b, batch, w)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), T["grad_clip"])
            opt.step()
            sched.step()
            tot += float(loss)
            for k, v in parts.items():
                acc[k] = acc.get(k, 0.0) + v
        n = max(1, len(sampler))
        row = dict(epoch=ep, loss=tot / n, **{k: acc.get(k, 0.0) / n for k in LOSS_PARTS}, lr=sched.get_last_lr()[0],
                   sec=time.time() - t0, inner_val_idh_auc=float("nan"),     # fixed columns in every row
                   expert_mask_fraction=n_exp / max(1, n_all))
        if (ep + 1) % T["val_every"] == 0 or ep == epochs - 1:
            pv = run_inference(model, va_dl, dev, amp).merge(va_info, on="scan_id", how="left")
            score = idh_auc_df(pv)
            row["inner_val_idh_auc"] = score
            pv.assign(epoch=ep).to_csv(out / "inner_val_all_epochs.csv", mode="a", index=False,
                                       header=not (out / "inner_val_all_epochs.csv").exists())
            if np.isfinite(score) and score > best:
                best, best_ep = score, ep
                save_atomic(dict(model=model.state_dict(), epoch=ep, score=score), out / "best.pt")
        pd.DataFrame([row]).to_csv(out / "log.csv", mode="a", header=not (out / "log.csv").exists(), index=False)
        save_atomic(dict(model=model.state_dict(), opt=opt.state_dict(), sched=sched.state_dict(), epoch=ep,
                         best=best, best_epoch=best_ep), out / "last.pt")
        write_json(out / "progress.json", dict(epoch=ep, epochs=epochs, sec_per_epoch=row["sec"], best=best,
                                               best_epoch=best_ep, updated=now()))
        print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}, flush=True)
    if not (out / "best.pt").exists():      # inner AUROC undefined at every validation (rehearsal only)
        save_atomic(dict(model=model.state_dict(), epoch=epochs - 1, score=float("nan")), out / "best.pt")
        best_ep = epochs - 1
    # ---- the outer fold, once, with the best-epoch model
    model.load_state_dict(torch.load(out / "best.pt", map_location="cpu", weights_only=False)["model"])
    te = scans[scans.patient_id.isin(outer)].reset_index(drop=True)
    te_dl = DataLoader(FastSet(te, lab, train=False, seed=a.seed), batch_size=4, shuffle=False, num_workers=nw,
                       collate_fn=collate, worker_init_fn=worker_init, multiprocessing_context=ctx)
    po = run_inference(model, te_dl, dev, amp).merge(te[["scan_id", "timepoint", "visit", "fold"]], on="scan_id")
    po.to_csv(out / "oof_predictions.csv", index=False)
    pi = run_inference(model, va_dl, dev, amp).merge(va_info, on="scan_id", how="left")
    pi.to_csv(out / "inner_val_predictions.csv", index=False)
    mem = torch.cuda.max_memory_allocated() / 2**30 if dev.type == "cuda" else float("nan")
    first = po[po.visit == 1]
    write_json(out / "metrics.json", dict(best_inner_auc=best, best_epoch=best_ep, epochs=epochs,
                                          outer_first_exam_auc=idh_auc_df(first), n_outer_patients=len(outer),
                                          gpu_peak_gb=mem, minutes=(time.time() - t_job) / 60, finished=now()))
    (out / "DONE").write_text(now() + "\n")
    print(f"done {out.name}: best inner AUROC {best:.4f} at epoch {best_ep}; outer fold predicted", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", required=True)
    ap.add_argument("--fold", type=int, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--labels", choices=["true", "shuffled"], required=True)
    ap.add_argument("--perm-seed", type=int, default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.labels == "true":
        from .lock import verify
        verify(require=True)
    try:
        run(a)
    except FatalError as e:
        print(e, flush=True)
        sys.exit(EXIT_FATAL)
    except torch.cuda.OutOfMemoryError:
        traceback.print_exc()
        sys.exit(EXIT_OOM)
    except RuntimeError as e:
        traceback.print_exc()
        sys.exit(EXIT_OOM if "out of memory" in str(e).lower() else 1)


if __name__ == "__main__":
    main()
