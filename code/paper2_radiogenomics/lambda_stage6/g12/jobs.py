"""Job identities, folders and the job lists of the final stage (development part).
  masks__M2k          fold model k on every development examination (masks/<scan>/M2_fk.nii.gz)
  train__robust__true__f<k>_s<s>   segmentation-robust run
  post__rq3, post__xai            main run only, after every robust run is finished (anywhere)"""
from pathlib import Path

from .common import cfg, rh, run_dir


def folds():
    return rh("G12_FOLDS", list(range(cfg()["n_folds"])))


def seeds_of(variant):
    C = cfg()
    s = next((g["seeds"] for g in C["phase2"] if g["variant"] == variant), C["seeds"])
    keep = rh("G12_SEEDS", s)
    return [x for x in s if x in keep]


def train_id(variant, labels, fold, seed):
    return f"train__{variant}__{labels}__f{fold}_s{seed}"


def mask_id(source):
    return f"masks__{source.replace(':', '')}"


def job_dir(jid):
    return run_dir() / "jobs" / jid


def parse(jid):
    p = jid.split("__")
    if p[0] == "train":
        f, s = p[3].split("_")
        return dict(kind="train", variant=p[1], labels=p[2], fold=int(f[1:]), seed=int(s[1:]))
    if p[0] == "post":
        return dict(kind="post", what=p[1])
    return dict(kind="masks", source=p[1][:2] + ":" + p[1][2:])


def mask_jobs():
    return [dict(id=mask_id(s), kind="masks", group="masks", source=s, priority=0) for s in cfg()["masks"]["sources"]]


def phase2_jobs():
    C = cfg()
    out = []
    for pri, g in enumerate(C["phase2"], start=1):
        for s in seeds_of(g["variant"]):
            for k in folds():
                out.append(dict(id=train_id(g["variant"], "true", k, s), kind="train", group=g["variant"],
                                variant=g["variant"], labels="true", fold=k, seed=s, perm_seed=None, priority=pri))
    return out


def post_jobs():
    return [dict(id=f"post__{w}", kind="post", group="post", what=w, priority=9) for w in ("rq3", "xai")]


def done(jid):
    if jid.startswith("masks__"):
        return (run_dir() / "masks" / f"DONE_{jid.split('__')[1]}").exists()
    return (Path(job_dir(jid)) / "DONE").exists()
