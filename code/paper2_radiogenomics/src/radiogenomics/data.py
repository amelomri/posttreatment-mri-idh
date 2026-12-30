"""Datasets, mask selection, cropping, augmentation and the IDH-balanced same-patient batch sampler (Method 4.5-4.6).

Mask modes: "expert"; "M1" (fold ensemble); "M2:k" (fold model k); "sample" (training: the expert mask with
probability p_expert, otherwise a random fold-model mask with a random 1-2 voxel dilation or erosion; scans without an
expert mask always use a fold-model mask). The crop is the whole-lesion box of the selected mask plus margin_mm, so at
evaluation with automatic masks no expert information is used. Regions, the absent flags (fewer than 11 voxels) and
the descriptors are computed at 1 mm before the crop is resized to 128^3 (only crops larger than 128 are downscaled).
"""
import math

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from torch.utils.data import Dataset, Sampler

from .clinical import AGE_MEAN, AGE_SD
from .labels import subtype
from .regions import REGIONS, descriptors, morph_labels, region_masks


def patient_labels(patients_csv):
    pat = pd.read_csv(patients_csv)
    out = {}
    for _, r in pat.iterrows():
        idh = r.idh if isinstance(r.idh, str) and r.idh else None
        cod = r.codel if isinstance(r.codel, str) and r.codel else None
        cls, allowed = subtype(idh, cod)
        if cls is not None:
            out[r.patient_id] = (cls, allowed)
    return out


def _box(mask, margin, shape):
    idx = np.where(mask)
    if len(idx[0]) == 0:
        return tuple(slice(0, n) for n in shape)
    return tuple(slice(max(0, int(i.min()) - margin), min(n, int(i.max()) + 1 + margin)) for i, n in zip(idx, shape))


def _fit(x, size, mode):
    """x: (C, D, H, W) tensor -> (C, *size): isotropic downscale if larger, then centred zero padding"""
    dims = x.shape[1:]
    s = min(1.0, min(t / d for t, d in zip(size, dims)))
    if s < 1.0:
        new = [max(1, int(math.floor(d * s))) for d in dims]
        x = F.interpolate(x[None], size=new, mode=mode, **({} if mode == "nearest" else {"align_corners": False}))[0]
    pad = []
    for t, d in zip(reversed(size), reversed(x.shape[1:])):
        a = (t - d) // 2
        pad += [a, t - d - a]
    return F.pad(x, pad), s


def _rotation(deg, rng):
    """random rotation about the three axes, each angle uniform in [-deg, deg]: 3 x 3 matrix"""
    a = np.deg2rad(rng.uniform(-deg, deg, 3))
    cx, cy, cz = np.cos(a)
    sx, sy, sz = np.sin(a)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return torch.from_numpy(rz @ ry @ rx).float()


def rotate_batch(img, reg, rot):
    """img (B, C, D, H, W) bilinear, reg (B, R, D, H, W) nearest, rot (B, 3, 3); zero padding"""
    theta = torch.zeros(rot.shape[0], 3, 4, device=img.device, dtype=img.dtype)
    theta[:, :, :3] = rot.to(img.dtype)
    grid = F.affine_grid(theta, (img.shape[0], 1) + tuple(img.shape[2:]), align_corners=False)
    img = F.grid_sample(img, grid, mode="bilinear", padding_mode="zeros", align_corners=False)
    reg = F.grid_sample(reg, grid.to(reg.dtype), mode="nearest", padding_mode="zeros", align_corners=False)
    return img, reg


def _rotate(img, reg, deg, rng):
    out = rotate_batch(img[None], reg[None], _rotation(deg, rng)[None])
    return out[0][0], out[1][0]


class ScanSet(Dataset):
    def __init__(self, rows, labels, cache_dir, prep, mask_mode, train=False, aug=None, seed=0):
        self.rows = rows.reset_index(drop=True)
        self.labels = labels
        self.cache = cache_dir
        self.prep = prep
        self.mode = mask_mode
        self.train = train
        self.aug = aug or {}
        self.seed = seed
        self.epoch = 0
        self.patients = self.rows.patient_id.tolist()

    def __len__(self):
        return len(self.rows)

    def _rng(self, i):
        info = torch.utils.data.get_worker_info()
        return np.random.default_rng([self.seed, self.epoch, i, info.id if info else 0])

    def _mask(self, z, rng):
        has_expert = "mask_expert" in z.files
        if self.mode == "sample":
            if has_expert and rng.random() < self.prep["mask_sampling"]["p_expert"]:
                return z["mask_expert"], "expert"
            k = int(rng.integers(0, 5))
            return morph_labels(z[f"mask_M2_{k}"], rng, self.prep["mask_sampling"]["morph_max_voxels"]), f"M2:{k}"
        if self.mode == "expert":
            if not has_expert:
                raise KeyError("no expert mask in this scan; use M1 for this cohort")
            return z["mask_expert"], "expert"
        if self.mode == "M1":
            return z["mask_M1"], "M1"
        if self.mode == "OOF":  # out-of-fold automatic mask (brats_overlap.py)
            return z["mask_OOF"], "OOF"
        if self.mode.startswith("M2:"):
            k = int(self.mode.split(":")[1])
            return z[f"mask_M2_{k}"], self.mode
        raise ValueError(self.mode)

    def __getitem__(self, i):
        r = self.rows.iloc[i]
        rng = self._rng(i)
        with np.load(f"{self.cache}/{r.scan_id}.npz") as z:
            seg, src = self._mask(z, rng)
            brain = z["brain"] > 0
            sp = tuple(float(s) for s in z["spacing"])
            image = z["image"]
        masks = region_masks(seg, brain, self.prep["ring_mm"], sp)
        present = np.array([masks[k].sum() >= self.prep["absent_min_voxels"] for k in REGIONS])
        desc = descriptors(masks, sp)
        box = _box(masks["whole"] | masks["ring"], int(round(self.prep["crop"]["margin_mm"])), seg.shape)
        img = torch.from_numpy(image[(slice(None),) + box].astype(np.float32))
        reg = torch.from_numpy(np.stack([masks[k][box] for k in REGIONS]).astype(np.float32))
        size = tuple(self.prep["crop"]["size"])
        img, scale = _fit(img, size, "trilinear")
        reg, _ = _fit(reg, size, "nearest")
        rot = torch.eye(3)
        if self.train:
            img, reg, rot = self._augment(img, reg, rng)
        cls, allowed = self.labels.get(r.patient_id, (-2, np.zeros(3, np.float32)))
        age = pd.to_numeric(pd.Series([r.get("age")]), errors="coerce").iloc[0]
        age = torch.tensor([0.0, 1.0] if not np.isfinite(age) else [(age - AGE_MEAN) / AGE_SD, 0.0],
                           dtype=torch.float32)     # (scaled age, missing flag): the only clinical model input
        return dict(image=img, age=age, regions=reg, present=torch.from_numpy(present), desc=torch.from_numpy(desc),
                    target=torch.tensor(cls), allowed=torch.from_numpy(np.asarray(allowed, np.float32)),
                    scale=torch.tensor(scale, dtype=torch.float32), scan_id=r.scan_id, patient_id=r.patient_id,
                    mask_source=src, rot=rot)

    def _augment(self, img, reg, rng):
        a = self.aug
        for ax in (1, 2, 3):
            if rng.random() < a.get("flip", 0.5):
                img, reg = img.flip(ax), reg.flip(ax)
        rot = torch.eye(3)
        if a.get("rotate_deg", 0) > 0:
            if a.get("rotate_in_batch", False):   # angles drawn here, rotation done by train.py on the GPU (batched)
                rot = _rotation(a["rotate_deg"], rng)
            else:
                img, reg = _rotate(img, reg, a["rotate_deg"], rng)
        if rng.random() < a.get("p_intensity", 0.5):
            for c in range(img.shape[0]):
                img[c] = img[c] * rng.uniform(*a["intensity_scale"]) + rng.uniform(*a["intensity_shift"])
                if rng.random() < 0.3:  # gamma on the min-max range of the channel, sign-preserving
                    g = rng.uniform(*a["gamma"])
                    lo, hi = img[c].min(), img[c].max()
                    if hi > lo:
                        img[c] = ((img[c] - lo) / (hi - lo)) ** g * (hi - lo) + lo
        return img, reg, rot


def collate(batch):
    out = {}
    for k in batch[0]:
        v = [b[k] for b in batch]
        out[k] = torch.stack(v) if isinstance(v[0], torch.Tensor) else v
    return out


class BalancedPairSampler(Sampler):
    """IDH-balanced batches of up to batch_size scans: the next patient is drawn from the IDH group (wildtype / mutant)
    with fewer scans in the batch so far (each group re-drawn when used up, i.e. the smaller one oversampled), so a
    batch holds about as many IDH-mutant as IDH-wildtype scans; a patient with two or more
    scans contributes two different scans (drawn anew each epoch) to the SAME batch (supervised contrastive positives
    and the agreement term). An epoch has ceil(n_scans / batch_size) batches. idh: per scan 0 / 1 (-1 unknown ->
    counted with the larger group)."""

    def __init__(self, patients, idh, batch_size=8, seed=0):
        self.batch_size, self.seed, self.epoch = batch_size, seed, 0
        by, lab = {}, {}
        for i, (p, y) in enumerate(zip(patients, idh)):
            by.setdefault(p, []).append(i)
            lab.setdefault(p, int(y))
        self.groups = {0: [v for p, v in by.items() if lab[p] == 0], 1: [v for p, v in by.items() if lab[p] == 1]}
        unknown = [v for p, v in by.items() if lab[p] not in (0, 1)]
        self.groups[max(self.groups, key=lambda g: len(self.groups[g]))] += unknown
        self.groups = {g: v for g, v in self.groups.items() if v}
        self.n_scans = len(patients)

    def set_epoch(self, e):
        self.epoch = e

    def _batches(self):
        rng = np.random.default_rng([self.seed, self.epoch])
        queues = {g: [] for g in self.groups}

        def nxt(g):
            if not queues[g]:
                queues[g] = [list(rng.choice(v, 2, replace=False)) if len(v) >= 2 else [v[0]]
                             for v in (self.groups[g][j] for j in rng.permutation(len(self.groups[g])))]
            return queues[g].pop()
        n_batches = max(1, math.ceil(self.n_scans / self.batch_size))
        keys = sorted(self.groups)
        out = []
        for b_i in range(n_batches):
            b, n = [], {g: 0 for g in keys}
            while len(b) < self.batch_size:
                low = min(n.values())                       # the group with fewer scans in this batch so far
                g = [g for g in keys if n[g] == low][int(rng.integers(sum(n[g] == low for g in keys)))]
                u = nxt(g)
                if len(b) + len(u) > self.batch_size:
                    queues[g].append(u)                     # does not fit: kept for the next batch
                    break
                b += u
                n[g] += len(u)
            out.append([int(x) for x in b])
        return out

    def __iter__(self):
        return iter(self._batches())

    def __len__(self):
        return max(1, math.ceil(self.n_scans / self.batch_size))
