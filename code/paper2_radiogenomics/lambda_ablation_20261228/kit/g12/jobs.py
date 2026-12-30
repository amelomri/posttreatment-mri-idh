"""Job identities, folders and the job lists of the ablation campaign (AMENDMENT_ablation_20261228.md).
  train__<ablation>__true__f<k>_s<s>          one fit (outer fold k, seed s): oof_predictions.csv of that fit
  post__detinf-<scope>-<ablation>             deterministic re-inference of the 15 fits of one ablation with one mask
                                              source (scope eligible = pass c, independent = pass d)"""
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


# ------------------------------------------------------------------------------------------- ablation campaign
def fit_jobs(variant, priority):
    """the fits of one ablation: outer folds x seeds (15; rehearsal: G12_FOLDS / G12_SEEDS subsets)"""
    return [dict(id=train_id(variant, "true", k, s), kind="train", group=variant, variant=variant, labels="true",
                 fold=k, seed=s, perm_seed=None, priority=priority) for s in seeds_of(variant) for k in folds()]


def detinf_id(variant, scope):
    return f"post__detinf-{scope}-{variant}"


def detinf_jobs(variant, priority):
    return [dict(id=detinf_id(variant, sc), kind="post", group="post", what="detinf", variant=variant, scope=sc,
                 priority=priority) for sc in cfg()["detinf"]["scopes"]]
