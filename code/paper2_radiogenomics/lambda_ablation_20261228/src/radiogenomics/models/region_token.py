"""Region-token CNN-Transformer (Method 4.3) and the deep baselines B3 (3D ResNet-18) and B4 (multi-task
segmentation + genotype network).

Region-token model: CNN encoder (nnU-Net encoder stages 0-2, 128 channels at 1/4 resolution) -> masked average
pooling per region (ET, NETC, SNFH, RC, ring, whole lesion) -> + descriptor MLP + region embedding -> learned
"absent" token for regions with fewer than 11 voxels -> [CLS] + 6 tokens through a 4-layer Transformer -> 3-class
subtype head and a 64-d L2-normalised projection head on [CLS]. The last layer's [CLS] attention to each region token
is returned for the attention analysis. Ablation A3 (model.token_mixer: mean; AMENDMENT_ablation_20261228.md): the
same region tokens, then their mean instead of the [CLS] token and the Transformer (attn=None).

Age (model.age_input, all architectures, so that the image part is compared fairly): the scaled age at the scan and a
missing flag (data.py) go through a small MLP whose output is ADDED to the pooled representation before the subtype
head (and the projection head of the region-token model). Treatment variables are never inputs (clinical.py).
"""
from pathlib import Path

import torch
import torch.nn.functional as F
from torch import nn

from ..regions import N_DESC, REGIONS
from .nnunet_encoder import NnunetEncoder, build_unet, load_weights


class Block(nn.Module):
    """pre-norm Transformer layer that also returns the attention weights (averaged over heads)"""

    def __init__(self, d, heads, mlp_ratio, dropout):
        super().__init__()
        self.n1, self.n2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.attn = nn.MultiheadAttention(d, heads, dropout=dropout, batch_first=True)
        self.mlp = nn.Sequential(nn.Linear(d, d * mlp_ratio), nn.GELU(), nn.Dropout(dropout),
                                 nn.Linear(d * mlp_ratio, d), nn.Dropout(dropout))
        self.drop = nn.Dropout(dropout)

    def forward(self, x):
        h = self.n1(x)
        a, w = self.attn(h, h, h, need_weights=True, average_attn_weights=True)
        x = x + self.drop(a)
        return x + self.mlp(self.n2(x)), w


class AgeInput(nn.Module):
    def __init__(self, d, on):
        super().__init__()
        self.on = bool(on)
        self.mlp = nn.Sequential(nn.Linear(2, d), nn.GELU(), nn.Linear(d, d)) if self.on else None

    def forward(self, h, batch):
        return h + self.mlp(batch["age"].to(h.dtype)) if self.on and "age" in batch else h


def make_encoder(cfg, model_folder):
    m = cfg["model"]
    ckpt = None
    if m["encoder"] == "nnunet":
        ckpt = Path(model_folder) / f"fold_{m['encoder_fold']}" / cfg.get("checkpoint", "checkpoint_final.pth")
    return NnunetEncoder(model_folder, ckpt, n_stages=m["encoder_stages"])


class RegionTokenNet(nn.Module):
    def __init__(self, cfg, model_folder):
        super().__init__()
        m = cfg["model"]
        d = m["width"]
        self.cfg = m
        self.mixer = m.get("token_mixer", "transformer")      # ablation A3 (amendment 2026-12-28): "mean"
        if self.mixer not in ("transformer", "mean"):
            raise ValueError(f"model.token_mixer: {self.mixer}")
        self.encoder = make_encoder(cfg, model_folder)
        c = self.encoder.out_channels
        self.stride = self.encoder.stride
        self.reduce = nn.Identity() if c == d else nn.Conv3d(c, d, 1)
        self.desc_mlp = nn.Sequential(nn.Linear(N_DESC, 64), nn.GELU(), nn.Linear(64, d))
        self.region_emb = nn.Parameter(torch.zeros(len(REGIONS), d))
        self.absent = nn.Parameter(torch.zeros(len(REGIONS), d))
        self.cls = nn.Parameter(torch.zeros(1, 1, d)) if self.mixer == "transformer" else None
        for p in (self.region_emb, self.absent, self.cls):
            if p is not None:
                nn.init.trunc_normal_(p, std=0.02)
        n_layers = m["layers"] if self.mixer == "transformer" else 0      # A3: no [CLS] token, no Transformer
        self.blocks = nn.ModuleList([Block(d, m["heads"], m["mlp_ratio"], m["dropout"]) for _ in range(n_layers)])
        self.norm = nn.LayerNorm(d)
        self.head = nn.Linear(d, 3)
        self.proj = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, m["proj_dim"]))
        self.age = AgeInput(d, m.get("age_input", False))

    def forward(self, batch):
        f = self.reduce(self.encoder(batch["image"]))                     # B, d, D/4, H/4, W/4
        if not self.cfg["region_tokens"]:                                 # ablation 1: global average pooling
            x = self.age(self.norm(f.mean(dim=(2, 3, 4))), batch)
            return dict(logits=self.head(x), z=F.normalize(self.proj(x), dim=-1), attn=None)
        w = F.avg_pool3d(batch["regions"], self.stride)                   # B, R, D/4, H/4, W/4 (soft occupancy)
        tok = torch.einsum("bcxyz,brxyz->brc", f, w) / (w.sum(dim=(2, 3, 4))[..., None] + 1e-6)
        if self.cfg["descriptors"]:
            tok = tok + self.desc_mlp(batch["desc"])
        tok = tok + self.region_emb[None]
        present = batch["present"][..., None]
        if self.cfg["absent_token"]:
            tok = torch.where(present, tok, self.absent[None].expand_as(tok))
        else:                                                             # ablation 2: zero vector
            tok = tok * present
        if self.mixer == "mean":                                          # ablation A3: mean over ALL region tokens
            h = self.age(self.norm(tok.mean(dim=1)), batch)               # (absent ones carry the absent token)
            return dict(logits=self.head(h), z=F.normalize(self.proj(h), dim=-1), attn=None)
        x = torch.cat([self.cls.expand(tok.shape[0], -1, -1), tok], dim=1)
        attn = None
        for blk in self.blocks:
            x, attn = blk(x)
        h = self.age(self.norm(x[:, 0]), batch)
        return dict(logits=self.head(h), z=F.normalize(self.proj(h), dim=-1), attn=attn[:, 0, 1:])


class ResNet18(nn.Module):
    """B3: 3D ResNet-18 end-to-end on the crop (5 channels + the whole-lesion mask as a 6th channel)"""

    def __init__(self, cfg):
        super().__init__()
        from monai.networks.nets import resnet18
        self.lesion = cfg["model"].get("lesion_channel", True)
        self.net = resnet18(spatial_dims=3, n_input_channels=5 + int(self.lesion), num_classes=3)
        d = self.net.fc.in_features
        self.net.fc = nn.Identity()
        self.head = nn.Linear(d, 3)
        self.age = AgeInput(d, cfg["model"].get("age_input", False))

    def forward(self, batch):
        x = batch["image"]
        if self.lesion:
            x = torch.cat([x, batch["regions"][:, REGIONS.index("whole"), None]], dim=1)
        return dict(logits=self.head(self.age(self.net(x), batch)), z=None, attn=None)


class MultiTask(nn.Module):
    """B4: MTTU-Net-style multi-task network. Full nnU-Net U-Net (segmentation of NETC/SNFH/ET/RC from the crop)
    with a Transformer on the bottleneck tokens and a genotype head; trained with genotype CE + seg_weight x (CE + Dice)
    against the training mask."""

    def __init__(self, cfg, model_folder):
        super().__init__()
        m = cfg["model"]
        self.unet = build_unet(model_folder)
        if m.get("encoder", "nnunet") == "nnunet":
            load_weights(self.unet, Path(model_folder) / f"fold_{m['encoder_fold']}" / cfg.get(
                "checkpoint", "checkpoint_final.pth"))
        c = self.unet.encoder.output_channels[-1]
        d = m["width"]
        self.inp = nn.Linear(c, d)
        self.pos = nn.Parameter(torch.zeros(1, 512, d))
        nn.init.trunc_normal_(self.pos, std=0.02)
        self.blocks = nn.ModuleList([Block(d, m["heads"], m["mlp_ratio"], m["dropout"])
                                     for _ in range(m.get("bottleneck_layers", 2))])
        self.norm = nn.LayerNorm(d)
        self.head = nn.Linear(d, 3)
        self.age = AgeInput(d, m.get("age_input", False))

    def forward(self, batch):
        skips = self.unet.encoder(batch["image"])
        seg = self.unet.decoder(skips)
        t = self.inp(skips[-1].flatten(2).transpose(1, 2))
        t = t + self.pos[:, : t.shape[1]]
        for blk in self.blocks:
            t, _ = blk(t)
        return dict(logits=self.head(self.age(self.norm(t.mean(1)), batch)), z=None, attn=None, seg=seg)


def build_model(cfg, model_folder):
    arch = cfg["model"].get("arch", "region_token")
    if arch == "region_token":
        return RegionTokenNet(cfg, model_folder)
    if arch == "resnet18":
        return ResNet18(cfg)
    if arch == "multitask":
        return MultiTask(cfg, model_folder)
    raise ValueError(arch)
