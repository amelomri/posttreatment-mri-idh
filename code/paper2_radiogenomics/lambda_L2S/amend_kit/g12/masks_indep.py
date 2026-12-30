"""Amendment A: automatic masks of the independent nnU-Net (one model, "all" fold, final checkpoint, no TTA) for every
DEVELOPMENT examination (inputs.scans refuses any held-out or unknown patient). Same prediction and QC code as the
Stage 4 masks (g12.masks.predict / qc). Output: <out>/<scan_id>/indep.nii.gz, qc_indep.csv, DONE_indep.
  python -m g12.masks_indep --model <nnUNet_results/.../nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres> --out <dir>"""
import argparse
import os
import time
from pathlib import Path

import pandas as pd

from .common import env_path, log, now, rh, write_json
from . import inputs
from .masks import predict, qc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    from .lock import verify
    verify(require=True)
    from radiogenomics.nnunet_masks import build_predictor, write_inputs
    import torch
    for k in ("nnUNet_raw", "nnUNet_preprocessed", "nnUNet_results"):
        os.environ.setdefault(k, "/tmp/nnunet_unused")
    dev = os.environ.get("G12_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
    ck = Path(a.model) / "fold_all" / "checkpoint_final.pth"
    if not ck.exists():
        raise SystemExit(f"missing {ck}")
    model = build_predictor(dict(model_folder=a.model, configuration="3d_fullres", folds=["all"],
                                 checkpoint="checkpoint_final.pth", device=dev), tta=False)
    model[0].perform_everything_on_device = dev == "cuda"
    model[0].tile_step_size = rh("G12_TILE_STEP", 0.5)      # nnU-Net default; rehearsal (CPU) only: larger step
    S, data, out = inputs.scans(), env_path("G12_DATA"), Path(a.out)
    rows, t0 = [], time.time()
    for i, r in enumerate(S.itertuples(), 1):
        d = out / r.scan_id
        f = d / "indep.nii.gz"
        if not f.exists():
            row = pd.Series({k: str(data / getattr(r, k)) for k in ("t1n", "t1c", "t2w", "t2f")} | {"scan_id": r.scan_id})
            files = write_inputs(row, env_path("G12_RUN") / "nnunet_inputs")
            d.mkdir(parents=True, exist_ok=True)
            predict(model, files, f)
            write_json(d / "info_indep.json", dict(scan_id=r.scan_id, patient_id=r.patient_id, source="independent",
                                                   checkpoint=str(ck), tta=False, written=now()))
        rows.append(qc(r.scan_id, f, data / r.expert_mask) | {"patient_id": r.patient_id})
        log(f"independent masks: {i}/{len(S)} {r.scan_id} ({(time.time() - t0) / i:.1f} s/examination)")
    pd.DataFrame(rows).to_csv(out / "qc_indep.csv", index=False)
    (out / "DONE_indep").write_text(now() + "\n")


if __name__ == "__main__":
    main()
