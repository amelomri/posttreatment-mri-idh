"""Helper of check_cpu.py (one process per code version; CPU, tiny synthetic tensors, no data, no training step).
Builds a region-token model from a configuration JSON with the src folder given (frozen project src or the dated
copy), optionally loads a state dict, runs one forward pass in eval mode on a fixed synthetic batch
(2 x C x 32^3 image, 6 regions with some absent, descriptors, age) and one backward pass of the subtype logits only
(to list the parameters the subtype loss can train; no optimiser step). Saves the outputs, the inputs of the first
Transformer block and of the final LayerNorm (hooks), and the state dict.
  python -I -B cpu_probe.py --src <src> --model-folder <models/nnunet_v1> --cfg <cfg.json> --out <file.pt> [--load sd.pt]
"""
import argparse
import json
import sys

ap = argparse.ArgumentParser()
ap.add_argument("--src", required=True)
ap.add_argument("--model-folder", required=True)
ap.add_argument("--cfg", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--load", default=None)
ap.add_argument("--strict", type=int, default=1)
a = ap.parse_args()
sys.path.insert(0, a.src)

import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402

torch.set_num_threads(1)
torch.use_deterministic_algorithms(True)
from radiogenomics.models import build_model  # noqa: E402
import radiogenomics.models.region_token as RT  # noqa: E402

cfg = json.load(open(a.cfg))
torch.manual_seed(a.seed)
m = build_model(cfg, a.model_folder)
info = dict(src=a.src, module_file=RT.__file__, mixer=getattr(m, "mixer", "(frozen code: transformer)"))
init_sd = {k: v.clone() for k, v in m.state_dict().items()}
if a.load:
    obj = torch.load(a.load, weights_only=True)            # another probe's output: its state dict "sd"
    r = m.load_state_dict(obj["sd"] if "sd" in obj else obj, strict=bool(a.strict))
    info.update(missing=list(r.missing_keys), unexpected=list(r.unexpected_keys))
m.eval()
cin = next(mod for mod in m.modules() if isinstance(mod, torch.nn.Conv3d)).in_channels
g = torch.Generator().manual_seed(123)
B, S = 2, 32
present = torch.tensor([[1, 1, 0, 1, 0, 1], [1, 0, 1, 1, 1, 0]], dtype=torch.bool)
batch = dict(image=torch.randn(B, cin, S, S, S, generator=g),
             regions=(torch.rand(B, 6, S, S, S, generator=g) > 0.7).float() * present[:, :, None, None, None],
             desc=torch.randn(B, 6, 4, generator=g) * present[..., None],
             present=present,
             age=torch.tensor([[0.3, 0.0], [-0.5, 0.0]]))
cap = {}
if len(getattr(m, "blocks", [])):
    m.blocks[0].register_forward_pre_hook(lambda mod, inp: cap.__setitem__("blk0_in", inp[0].detach().clone()))
m.norm.register_forward_pre_hook(       # first call only; returns None (a returned value would replace the input)
    lambda mod, inp: None if "norm_in" in cap else cap.__setitem__("norm_in", inp[0].detach().clone()))
with torch.no_grad():
    out = m(batch)
p = F.softmax(out["logits"].float(), dim=-1)
pmut = p[:, 1] + p[:, 2]
# parameters reached by the subtype loss (arm A and the ablations: cross-entropy only, lambda_supcon = lambda_agree = 0)
m.zero_grad(set_to_none=True)
m(batch)["logits"].sum().backward()
used = {n: q.numel() for n, q in m.named_parameters() if q.grad is not None}
allp = {n: q.numel() for n, q in m.named_parameters()}
unused_top = sorted({n.split(".")[0] for n in allp if n not in used})
info.update(in_channels=cin, logits_shape=list(out["logits"].shape), attn_is_none=out["attn"] is None,
            pmut=[float(x) for x in pmut], params_total=sum(allp.values()), params_used_by_subtype_loss=sum(used.values()),
            unused_by_subtype_loss=unused_top,
            n_blocks=len(getattr(m, "blocks", [])), has_cls=getattr(m, "cls", None) is not None)
torch.save(dict(logits=out["logits"], z=out["z"], attn=out["attn"], pmut=pmut, present=present,
                blk0_in=cap.get("blk0_in"), norm_in=cap.get("norm_in"), sd=m.state_dict(), init_sd=init_sd), a.out)
json.dump(info, open(a.out + ".json", "w"), indent=1)
print(json.dumps(info))
