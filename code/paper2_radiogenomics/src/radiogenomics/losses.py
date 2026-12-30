"""Losses (Method 4.4): L = L_cls + lambda_s L_supcon + lambda_a L_agree (+ segmentation loss for baseline B4).

L_supcon: supervised contrastive loss (Khosla et al. 2020) on the binary IDH label (temperature tau = 0.1): for each
scan, the positives are all other scans in the batch with the same IDH status (including the patient's other scan),
every other scan is in the denominator. It replaces the earlier patient-level InfoNCE (positives = same patient only),
which pulled scans of one patient together whatever their genotype signal. L_agree keeps the same-patient term: the
symmetric KL between the subtype probabilities of two scans of one patient."""
import numpy as np
import torch
import torch.nn.functional as F


def class_weights(targets, balanced_idh=False):
    """inverse class frequency over the fully labelled training scans, normalised to mean 1. With IDH-balanced batches
    (data.BalancedPairSampler) the frequency is the one the sampler produces: wildtype 1/2, the two IDH-mutant classes
    1/2 split in their training proportion, so the weights only correct the intact / codeleted imbalance."""
    t = np.asarray([x for x in targets if x >= 0])
    n = np.bincount(t, minlength=3).astype(np.float64)
    if balanced_idh and n[0] > 0 and n[1:].sum() > 0:
        f = np.array([0.5, 0.5 * n[1] / n[1:].sum(), 0.5 * n[2] / n[1:].sum()])
    else:
        f = n / max(n.sum(), 1)
    w = np.where(f > 0, 1.0 / np.maximum(f, 1e-12), 0.0)
    return torch.tensor(w / w[w > 0].mean(), dtype=torch.float32)


def partial_ce(logits, allowed, weights):
    """class-weighted cross-entropy that also accepts partial labels: -log of the summed probability of the allowed
    classes (one class for full labels; classes 1 and 2 for IDH-mutant cases without a 1p/19q result)"""
    logp = F.log_softmax(logits.float(), dim=1)
    ll = torch.logsumexp(logp + torch.log(allowed.clamp_min(1e-12)), dim=1)
    w = (allowed * weights.to(allowed.device)).sum(1) / allowed.sum(1).clamp_min(1)
    return -(w * ll).sum() / w.sum().clamp_min(1e-6)


def _same_patient(patients, device):
    ids = {p: i for i, p in enumerate(sorted(set(patients)))}
    p = torch.tensor([ids[x] for x in patients], device=device)
    same = p[:, None] == p[None, :]
    same.fill_diagonal_(False)
    return same


def idh_targets(target):
    """1 IDH-mutant (classes 1, 2 and partial -1), 0 wildtype, -1 unknown (not used)"""
    return torch.where(target == 0, 0, torch.where(target >= -1, 1, -1))


def supcon(z, idh, tau):
    """supervised contrastive loss over the L2-normalised projections z (B, d) with binary labels idh (B,): mean over
    anchors that have at least one positive of -mean_{p in P(i)} log softmax_{k != i}(z_i.z_k / tau)[p]"""
    if z is None:
        return None
    lab = idh.to(z.device)
    ok = lab >= 0
    pos = (lab[:, None] == lab[None, :]) & ok[:, None] & ok[None, :]
    eye = torch.eye(len(z), dtype=torch.bool, device=z.device)
    pos = pos & ~eye
    anchors = pos.any(1)
    if not anchors.any():
        return z.sum() * 0.0
    sim = (z.float() @ z.float().t()) / tau
    sim = sim.masked_fill(eye | ~ok[None, :], float("-inf"))
    logprob = sim - torch.logsumexp(sim, dim=1, keepdim=True)
    mean_pos = torch.where(pos, logprob, torch.zeros_like(logprob)).sum(1) / pos.sum(1).clamp_min(1)
    return -mean_pos[anchors].mean()


def agreement(logits, patients):
    """symmetric KL divergence between the subtype probabilities of two scans of the same patient"""
    same = torch.triu(_same_patient(patients, logits.device), diagonal=1)
    if not same.any():
        return logits.sum() * 0.0
    logp = F.log_softmax(logits.float(), dim=1)
    i, j = torch.where(same)
    kl_ij = (logp[i].exp() * (logp[i] - logp[j])).sum(1)
    kl_ji = (logp[j].exp() * (logp[j] - logp[i])).sum(1)
    return (0.5 * (kl_ij + kl_ji)).mean()


def seg_loss(seg_logits, regions):
    """B4: CE + soft Dice against the label map rebuilt from the region channels (ET, NETC, SNFH, RC, ...)"""
    lab = (1 * regions[:, 1] + 2 * regions[:, 2] + 3 * regions[:, 0] + 4 * regions[:, 3]).long().clamp_max(4)
    ce = F.cross_entropy(seg_logits.float(), lab)
    p = torch.softmax(seg_logits.float(), 1)[:, 1:]
    oh = F.one_hot(lab, 5).permute(0, 4, 1, 2, 3)[:, 1:].float()
    inter = (p * oh).sum((2, 3, 4))
    dice = (2 * inter + 1) / (p.sum((2, 3, 4)) + oh.sum((2, 3, 4)) + 1)
    return ce + (1 - dice.mean())
