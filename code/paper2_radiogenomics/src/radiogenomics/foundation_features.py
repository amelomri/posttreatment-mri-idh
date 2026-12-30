"""Baseline B5: features from the BrainIAC foundation model (Tak et al., Nature Neuroscience 2026), then the
classical classifiers of classical.py (logistic regression) on them. Optional: BrainIAC's weights are for
non-commercial research only.

BrainIAC takes one 3D volume, resized to 96^3 and z-scored over its non-zero voxels; its IDH task uses FLAIR and
T1c. Here: the lesion crop of each scan (expert mask by default) from the preprocessed cache, FLAIR and T1c each
resized to 96^3, z-scored over non-zero voxels, encoded; the two feature vectors are concatenated.
Output: work/features/brainiac_<mask>.csv, then e.g.
  python -m radiogenomics.classical --setting E2 --features brainiac_expert --model l1_logreg

Setup (once): git clone https://github.com/AIM-KannLab/BrainIAC; download the weights from the Dropbox link of its
README into BrainIAC/src/checkpoints/. Then complete load_encoder() below from BrainIAC/src/quickstart.ipynb (the
lines that build the model and load the checkpoint); the rest of this module needs no change.

Run (DGX):  python -m radiogenomics.foundation_features --repo ~/BrainIAC --mask expert
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

from .io_utils import load_yaml, paths

CHANNELS = {"t2f": 3, "t1c": 1}  # FLAIR and T1c: positions in the cached 5-channel image


def load_encoder(repo, device):
    """return a torch module that maps (B, 1, 96, 96, 96) to (B, D) features.
    Fill in from BrainIAC/src/quickstart.ipynb; the API could not be checked before cloning the repository."""
    sys.path.insert(0, str(Path(repo) / "src"))
    raise NotImplementedError("complete load_encoder() from BrainIAC/src/quickstart.ipynb (model + checkpoint)")


def volume(z, mask_key, ch, margin):
    img, seg = z["image"][ch].astype(np.float32), z[mask_key]
    idx = np.where(seg > 0)
    if len(idx[0]):
        sl = tuple(slice(max(0, i.min() - margin), i.max() + 1 + margin) for i in idx)
        img = img[sl]
    t = F.interpolate(torch.from_numpy(img)[None, None], size=(96, 96, 96), mode="trilinear", align_corners=False)
    nz = t != 0
    if nz.any():
        t = torch.where(nz, (t - t[nz].mean()) / (t[nz].std() + 1e-6), t)
    return t


@torch.no_grad()
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--mask", default="expert")
    a = ap.parse_args()
    P, prep = paths(), load_yaml("preprocessing.yaml")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    enc = load_encoder(a.repo, device).eval().to(device)
    key = {"expert": "mask_expert", "M1": "mask_M1", "OOF": "mask_OOF"}[a.mask]
    margin = int(prep["crop"]["margin_mm"])
    rows = []
    for sid in pd.read_csv(P["work"]["manifest"]).scan_id:
        f = Path(P["work"]["cache"]) / f"{sid}.npz"
        if not f.exists():
            continue
        with np.load(f) as z:
            if key not in z.files:
                continue
            r = dict(scan_id=sid)
            for name, ch in CHANNELS.items():
                v = enc(volume(z, key, ch, margin).to(device)).flatten(1)[0].float().cpu().numpy()
                r.update({f"{name}_{i}": x for i, x in enumerate(v)})
            rows.append(r)
    out = Path(P["work"]["features"]) / f"brainiac_{a.mask}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print("wrote", out, len(rows), "scans")


if __name__ == "__main__":
    main()
