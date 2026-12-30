"""A1: automatic masks of the held-out UCSF-ALPTDG and UCSD-PTGBM examinations, with the FROZEN prediction and QC code
(g12.masks.build / predict / qc; g12.masks_indep settings: "all" fold, final checkpoint; no TTA).
  eligible fold model (the first fold that never saw the patient, M1 = 5-fold ensemble if none saw them;
  g12.inputs.mask_source rule, applied on the Mac) -> masks/<scan>/auto.nii.gz  (+ info_auto.json: source)
  independent nnU-Net (amendment A model, fold_all/checkpoint_final.pth)        -> masks/<scan>/indep.nii.gz
QC flags are recorded (qc_<job>.csv), never fatal: every mask is used as predicted (protocol: automatic masks are
evaluated as they are).
  python -m fin.a1_masks <job id> <job folder>"""
import os
import sys
import time
from pathlib import Path

import pandas as pd

from .common import env_path, log, now, rehearsal, write_json, beat, shared, local, FatalError
from .jobs import mask_plan
from .scans import abs_row, final_scans


def _fake(row, f):
    """Mac rehearsal only (no nnU-Net on the Mac CPU): the expert mask eroded by one voxel stands in for the mask"""
    from g12.masks import _fake as fk
    fk(row["expert_mask"], row["label_map"], f)


def build_model(source):
    import torch
    for k in ("nnUNet_raw", "nnUNet_preprocessed", "nnUNet_results"):
        os.environ.setdefault(k, "/tmp/nnunet_unused")
    from g12.masks import build
    from g12.common import rh
    if source != "indep":
        return build(source)
    from radiogenomics.nnunet_masks import build_predictor
    dev = os.environ.get("G12_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
    mdir = env_path("FIN_INDEP")
    if not (mdir / "fold_all" / "checkpoint_final.pth").exists():
        raise FatalError(f"independent model missing: {mdir}")
    m = build_predictor(dict(model_folder=str(mdir), configuration="3d_fullres", folds=["all"],
                             checkpoint="checkpoint_final.pth", device=dev), tta=False)
    m[0].perform_everything_on_device = dev == "cuda"
    m[0].tile_step_size = rh("G12_TILE_STEP", 0.5)
    return m


def run(jid, out):
    from g12.masks import predict, qc
    from radiogenomics.nnunet_masks import write_inputs
    source, ids = mask_plan()[jid]
    S = final_scans().set_index("scan_id")
    name = "indep" if source == "indep" else "auto"
    mdir = shared() / "masks"
    model = None
    rows, t0 = [], time.time()
    for i, sid in enumerate(ids, 1):
        r = abs_row(S.loc[sid].to_dict() | {"scan_id": sid})
        d = mdir / sid
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{name}.nii.gz"
        if not f.exists():
            tmp = local() / "masks_tmp" / sid
            tmp.mkdir(parents=True, exist_ok=True)
            tf = tmp / f"{name}.nii.gz"
            if rehearsal() and os.environ.get("FIN_FAKE_MASKS"):
                _fake(r, tf)
            else:
                if model is None:
                    model = build_model(source)
                files = write_inputs(pd.Series({k: r[k] for k in ("t1n", "t1c", "t2w", "t2f")} | {"scan_id": sid}),
                                     local() / "nnunet_inputs")
                predict(model, files, tf)
            os.replace(tf, f) if tf.stat().st_dev == d.stat().st_dev else _copy(tf, f)
            write_json(d / f"info_{name}.json", dict(scan_id=sid, patient_id=r["patient_id"], source=source,
                                                     tta=False, written=now(), job=jid))
        rows.append(qc(sid, f, r["expert_mask"]) | dict(patient_id=r["patient_id"], set=r["set"], source=source,
                                                         mask=name))
        beat(f"{jid} {i}/{len(ids)}")
        log(f"{jid}: {i}/{len(ids)} {sid} ({(time.time() - t0) / i:.1f} s/examination)")
    pd.DataFrame(rows).to_csv(out / f"qc_{jid}.csv", index=False)


def _copy(src, dst):
    import shutil
    tmp = dst.with_name(dst.name + ".part")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
