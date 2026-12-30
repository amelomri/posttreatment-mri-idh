"""Shared helpers for training and prediction: device transfer, batched inference to a probability table."""
import numpy as np
import pandas as pd
import torch

from .regions import REGIONS

TENSOR_KEYS = ("image", "regions", "present", "desc", "target", "allowed", "rot", "age")


def to_device(batch, device):
    return {k: (v.to(device, non_blocking=True) if k in TENSOR_KEYS else v) for k, v in batch.items()}


@torch.no_grad()
def run_inference(model, loader, device, amp=True):
    model.eval()
    rows = []
    for batch in loader:
        b = to_device(batch, device)
        with torch.autocast("cuda", dtype=torch.bfloat16, enabled=amp and device.type == "cuda"):
            out = model(b)
        p = torch.softmax(out["logits"].float(), 1).cpu().numpy()
        attn = out["attn"].float().cpu().numpy() if out.get("attn") is not None else None
        for i, sid in enumerate(batch["scan_id"]):
            r = dict(scan_id=sid, patient_id=batch["patient_id"][i], mask_source=batch["mask_source"][i],
                     target=int(batch["target"][i]), p0=p[i, 0], p1=p[i, 1], p2=p[i, 2],
                     scale=float(batch["scale"][i]))
            r.update({f"present_{k}": bool(batch["present"][i, j]) for j, k in enumerate(REGIONS)})
            if attn is not None:
                r.update({f"attn_{k}": float(attn[i, j]) for j, k in enumerate(REGIONS)})
            rows.append(r)
    return pd.DataFrame(rows)


def seed_everything(seed):
    import random
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def worker_init(_):
    torch.set_num_threads(1)
