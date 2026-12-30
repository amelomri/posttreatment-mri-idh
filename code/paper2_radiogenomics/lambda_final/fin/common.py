"""Final evaluation, Phase A: paths, configuration, hashing, logging. The frozen amendment kit (g12) is imported
unchanged; this package adds only what the held-out and external sets need (scan lists, claims, A0).

Environment (set by remote/run_final.sh; on the Mac by mac/rehearsal_final.sh):
  FIN_KIT      this kit (lambda_final)               G12_KIT      frozen amendment kit copy (lambda_amend, code only)
  G12_PROJECT  the project (src/, configs/, models/nnunet_v1 plans)
  FIN_INPUTS   inputs_final/ (label-free)            G12_INPUTS   amendment inputs on amel-filesystem (lock verify)
  FIN_SHARED   shared folder of this run on amel-filesystem (claims/, jobs/, masks/, conds/)
  FIN_LOCAL    instance disk (npz cache, nnU-Net inputs)      FIN_PERSIST  this instance's folder on amel-filesystem
  FIN_DATA     Gate 0 data root (UCSF-ALPTDG, UCSF-PDGM)      FIN_UCSD     UCSD-PTGBM data root
  FIN_STAGE4   Stage 4 automatic masks (development, A0 only) FIN_INDEP    independent nnU-Net model folder
  G12_NNUNET   nnU-Net fold folders (fold_k/checkpoint_final.pth)          FIN_WORKER   worker id (main, w1, w2)
  FIN_REHEARSAL=1  Mac rehearsal (development stand-in data only)
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import yaml

KIT = Path(os.environ.get("FIN_KIT") or Path(__file__).resolve().parents[1])
AMEND_KIT = Path(os.environ.get("G12_KIT") or KIT.parent / "lambda_amend")
PROJECT = Path(os.environ.get("G12_PROJECT") or KIT.parent)
for p in (str(AMEND_KIT), str(PROJECT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)


class FatalError(SystemExit):
    def __init__(self, msg):
        super().__init__(f"FATAL: {msg}")
        self.msg = msg


EXIT_FATAL = 70


def env_path(name, default=None):
    v = os.environ.get(name)
    if v:
        return Path(v)
    if default is None:
        raise FatalError(f"environment variable {name} is not set")
    return Path(default)


def rehearsal():
    return os.environ.get("FIN_REHEARSAL") == "1"


def cfg():
    return yaml.safe_load((KIT / "configs" / "final.yaml").read_text())


def inputs():
    return env_path("FIN_INPUTS")


def shared():
    return env_path("FIN_SHARED")


def local():
    return env_path("FIN_LOCAL")


def home():
    """base of the model paths of models_final.json (Lambda: the home folder; Mac rehearsal: a stand-in tree)"""
    return Path(os.environ.get("FIN_HOME") or Path.home())


def procs(n):
    """process-pool size; FIN_MAX_PROCS caps it in the Mac rehearsal only (the real run always uses n)"""
    m = os.environ.get("FIN_MAX_PROCS")
    return max(1, min(n, int(m))) if rehearsal() and m else n


def worker():
    return os.environ.get("FIN_WORKER") or os.uname().nodename


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def code_files():
    """(name, path) of every file of this kit that defines the run (hashed into the final lock). The amendment kit
    and the project code are covered by the amendment lock (verified at A0), the Gate 0 kit by its own hash list."""
    fs = []
    for sub, pats in (("fin", ["*.py"]), ("configs", ["*.yaml"]), ("remote", ["*.sh", "*.txt"]),
                      ("mac", ["*.py", "*.sh"])):
        for pat in pats:
            fs += [(f"final/{p.relative_to(KIT)}", p) for p in sorted((KIT / sub).glob(pat))]
    return fs


def code_sha256():
    h = hashlib.sha256()
    for name, p in code_files():
        h.update(name.encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=1, default=str))
    os.replace(tmp, path)


def read_json(path):
    return json.loads(Path(path).read_text())


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(*a):
    print(f"[{now()}]", *a, flush=True)


def beat(what=""):
    """heartbeat of the running job (read by the instance guard and by the claim system)"""
    f = os.environ.get("FIN_BEAT_FILE")
    if f:
        Path(f).write_text(f"{now()} {what}\n")
