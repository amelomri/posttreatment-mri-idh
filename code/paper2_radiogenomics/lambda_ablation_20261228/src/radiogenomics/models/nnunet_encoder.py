"""The nnU-Net network of the segmentation step, rebuilt from plans.json without nnU-Net's trainer classes.

The segmentation models are nnU-Net PlainConvUNets (3d_fullres) with five input channels: t1n, t1c, t2w, t2f and the
subtraction clip(t1c - t1n, 0), each z-scored inside the brain, i.e. exactly the classifier's input. Stages 0-2 of the
encoder give 128 channels at 1/4 resolution (strides 1, 2, 2), the feature map used for region pooling.
"""
import pydoc
from pathlib import Path

import torch
from torch import nn

from ..io_utils import read_json


def _resolve(kwargs, req_import):
    kw = dict(kwargs)
    for k in req_import:
        if kw.get(k) is not None:
            kw[k] = pydoc.locate(kw[k])
    return kw


def build_unet(model_folder, configuration="3d_fullres"):
    plans = read_json(Path(model_folder) / "plans.json")
    arch = plans["configurations"][configuration]["architecture"]
    cls = pydoc.locate(arch["network_class_name"])
    ds = read_json(Path(model_folder) / "dataset.json")
    n_in = len(ds["channel_names"])
    n_out = len(ds["labels"])
    kw = _resolve(arch["arch_kwargs"], arch["_kw_requires_import"])
    return cls(input_channels=n_in, num_classes=n_out, deep_supervision=False, **kw)


def load_weights(net, checkpoint):
    ck = torch.load(checkpoint, map_location="cpu", weights_only=False)
    sd = {k.replace("_orig_mod.", "").replace("module.", ""): v for k, v in ck["network_weights"].items()}
    net.load_state_dict(sd, strict=True)
    return net


class NnunetEncoder(nn.Module):
    """stages 0..n_stages-1 of the nnU-Net encoder; output (B, C, D/s, H/s, W/s), C = 128 for 3 stages"""

    def __init__(self, model_folder, checkpoint=None, n_stages=3, configuration="3d_fullres"):
        super().__init__()
        net = build_unet(model_folder, configuration)
        if checkpoint is not None:
            load_weights(net, checkpoint)  # strict: the architecture must match the segmentation model exactly
        enc = net.encoder
        self.stem = getattr(enc, "stem", None)
        self.stages = nn.Sequential(*list(enc.stages)[:n_stages])
        self.out_channels = enc.output_channels[n_stages - 1]
        self.stride = 1
        for s in enc.strides[:n_stages]:
            self.stride *= int(s[0] if isinstance(s, (list, tuple)) else s)

    def forward(self, x):
        if self.stem is not None:
            x = self.stem(x)
        return self.stages(x)
