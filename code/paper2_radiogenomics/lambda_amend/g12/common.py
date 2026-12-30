"""Paths (from environment variables), configuration, hashing, logging and the fatal-failure exception.

Environment (set by remote/run.sh on Lambda, by mac/rehearsal.sh on the Mac):
  G12_KIT      this kit (lambda_amend)            G12_PROJECT  the project (src/radiogenomics, configs, models)
  G12_INPUTS   uploaded inputs (dev tables, lock)  G12_DATA     raw images (paths of dev_scans.csv are relative)
  G12_RUN      run folder (instance local disk)    G12_PERSIST  run folder on amel-filesystem (sync target)
  G12_CACHE    preprocessed crops (local disk)     G12_NNUNET   nnU-Net model folder (plans.json, fold_k/...)
  G12_DEVICE   cuda | mps | cpu                    G12_REHEARSAL=1  tiny rehearsal (2 epochs, subset)
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import yaml

KIT = Path(os.environ.get("G12_KIT") or Path(__file__).resolve().parents[1])
PROJECT = Path(os.environ.get("G12_PROJECT") or KIT.parent)
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))


class FatalError(SystemExit):
    """separation violation, missing or corrupt input, lock mismatch: stops the whole run"""

    def __init__(self, msg):
        super().__init__(f"FATAL: {msg}")
        self.msg = msg


EXIT_OOM = 75      # a job that ran out of GPU memory (re-queued by the scheduler, not a failure)
EXIT_FATAL = 70    # a job that found a fatal condition (separation violation, input missing)


def env_path(name, default=None):
    v = os.environ.get(name)
    if v:
        return Path(v)
    if default is None:
        raise FatalError(f"environment variable {name} is not set")
    return Path(default)


def run_dir():
    return env_path("G12_RUN")


def inputs_dir():
    return env_path("G12_INPUTS")


def rehearsal():
    return os.environ.get("G12_REHEARSAL") == "1"


def cfg():
    return yaml.safe_load((KIT / "configs" / "amend.yaml").read_text())


def rh(name, default):
    """rehearsal-only override (G12_REHEARSAL=1 and the variable set); the real run always gets the default"""
    v = os.environ.get(name)
    if rehearsal() and v not in (None, ""):
        return type(default)(v) if not isinstance(default, list) else [int(x) for x in v.split(",")]
    return default


def project_yaml(name):
    return yaml.safe_load((PROJECT / "configs" / name).read_text())


def deep_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out.get(k, {}), v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def variant_config(name):
    """configs/model.yaml (project) + amend 'common' + the variant's overrides"""
    m = project_yaml("model.yaml")
    base = {k: v for k, v in m.items() if k != "variants"}
    C = cfg()
    if name not in C["variants"]:
        raise FatalError(f"unknown variant {name}")
    out = deep_merge(deep_merge(base, C["common"]), C["variants"][name])
    out["train"]["batch_size"] = rh("G12_BATCH", out["train"]["batch_size"])
    return out


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def code_files():
    """(name, path) of every file whose content defines the run (hashed into the lock). Names are relative, so the
    hash is the same on the Mac and on Lambda."""
    fs = []
    for sub, pats in (("g12", ["*.py"]), ("configs", ["*.yaml"]), ("remote", ["*.sh", "*.txt"]),
                      ("nnunet", ["*.py", "*.sh", "lists/*"])):            # amendment A scripts and case lists
        for pat in pats:
            fs += [(f"kit/{p.relative_to(KIT)}", p) for p in sorted((KIT / sub).glob(pat))]
    fs += [(f"project/{p.relative_to(PROJECT)}", p) for p in sorted((PROJECT / "src/radiogenomics").rglob("*.py"))
           if "__pycache__" not in p.parts]
    for n in ("model.yaml", "preprocessing.yaml"):
        fs.append((f"project/configs/{n}", PROJECT / "configs" / n))
    for n in ("plans.json", "dataset.json"):
        fs.append((f"project/models/nnunet_v1/{n}", PROJECT / "models/nnunet_v1" / n))
    return fs


def code_sha256():
    h = hashlib.sha256()
    for name, p in code_files():
        h.update(name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text())


_HEARTBEAT = [time.time()]


def heartbeat():
    """called whenever the scheduler makes progress (checks, each preprocessed examination, each loop iteration)"""
    _HEARTBEAT[0] = time.time()


def last_heartbeat():
    return _HEARTBEAT[0]


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(*a):
    print(f"[{now()}]", *a, flush=True)
