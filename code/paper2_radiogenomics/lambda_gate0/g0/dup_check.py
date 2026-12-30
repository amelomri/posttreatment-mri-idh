"""Step 3: image comparison of the suspected duplicate identifiers (rule: configs/dupcheck.yaml, fixed in advance).

  python -m g0.dup_check [--quick]
--quick (local test only): 10 same-patient and 20 different-patient calibration pairs per type.
Protocol v6 targets: ALPTDG PID0063 / PID0138 and PID0098 / PID0099, and the 11 PDGM suspected groups; the PDGM-ALPTDG
clinical candidates are checked with the same rule.
-> reports/03_duplicates.md, duplicates/pairs.csv (suspected pairs with score, calibration percentiles and decision),
   duplicates/calibration.csv (same-patient and different-patient scores), duplicates/groups.csv,
   duplicates/rejected_links.csv (input of g0.resplit), duplicates/png/<pair>.png (visual check).
Uses T1c, brain and lesion masks only: no label, no model output. If PDGM is missing, only the ALPTDG pairs are
checked (the PDGM ones stay merged and are reported as not checked)."""
import argparse
import random
from concurrent.futures import ProcessPoolExecutor
from itertools import product

import numpy as np
import pandas as pd
import SimpleITK as sitk

from .common import ALP, DATA, FROZEN, JOBS, PDGM, cfg, md_table, out, write_md
from .imaging import read, same_grid

SP = 2.0   # mm
CACHE = {}


def prep(t1c_path, brain_path, seg_path):
    """T1c z-scored in the brain, brain mask and lesion mask, all at 2 mm (LPS)"""
    key = (str(t1c_path), str(brain_path), str(seg_path))
    if key in CACHE:
        return CACHE[key]
    img = read(t1c_path)
    if brain_path is not None and brain_path.exists():
        b = read(brain_path, sitk.sitkUInt8)
        b = b if same_grid(b, img) else sitk.Resample(b, img, sitk.Transform(), sitk.sitkNearestNeighbor, 0)
    else:
        b = sitk.BinaryFillhole(sitk.Cast(img != 0, sitk.sitkUInt8))
    s = read(seg_path, sitk.sitkFloat32)
    s = s if same_grid(s, img) else sitk.Resample(s, img, sitk.Transform(), sitk.sitkNearestNeighbor, 0)
    s = sitk.Cast(s > 0.5, sitk.sitkUInt8)
    size = [int(round(n * sp / SP)) for n, sp in zip(img.GetSize(), img.GetSpacing())]
    res = lambda im, interp: sitk.Resample(im, size, sitk.Transform(), interp, img.GetOrigin(),  # noqa: E731
                                           (SP, SP, SP), img.GetDirection(), 0, im.GetPixelID())
    img2 = res(sitk.SmoothingRecursiveGaussian(img, 1.0), sitk.sitkLinear)
    b2, s2 = res(b, sitk.sitkNearestNeighbor), res(s, sitk.sitkNearestNeighbor)
    a, m = sitk.GetArrayFromImage(img2), sitk.GetArrayFromImage(b2) > 0
    z = np.zeros_like(a, np.float32)
    if m.sum() > 10:
        z[m] = (a[m] - a[m].mean()) / (a[m].std() + 1e-6)
    zi = sitk.GetImageFromArray(z)
    zi.CopyInformation(img2)
    CACHE[key] = (zi, b2, s2)
    return CACHE[key]


def register(fixed, moving, fmask, kind, seed=0, mmask=None):
    """rigid (Euler3D) or affine (rigid first) moving -> fixed, Mattes MI inside the fixed brain mask. Initialised by
    aligning the centres of mass of the two BRAIN MASKS (local test 2026-11-29: moments of the z-scored intensities,
    negative outside the lesion, gave a start with no overlap -> "All samples map outside moving image buffer")."""
    def run(init):
        R = sitk.ImageRegistrationMethod()
        R.SetMetricAsMattesMutualInformation(50)
        R.SetMetricSamplingStrategy(R.RANDOM)
        R.SetMetricSamplingPercentage(0.25, seed)
        R.SetMetricFixedMask(fmask)
        R.SetInterpolator(sitk.sitkLinear)
        R.SetOptimizerAsRegularStepGradientDescent(learningRate=1.0, minStep=1e-4, numberOfIterations=300,
                                                   gradientMagnitudeTolerance=1e-6)
        R.SetOptimizerScalesFromPhysicalShift()
        R.SetShrinkFactorsPerLevel([4, 2, 1])
        R.SetSmoothingSigmasPerLevel([2, 1, 0])
        R.SetInitialTransform(init, inPlace=False)
        return R.Execute(fixed, moving)
    if mmask is not None:
        init = sitk.CenteredTransformInitializer(sitk.Cast(fmask, sitk.sitkFloat32), sitk.Cast(mmask, sitk.sitkFloat32),
                                                 sitk.Euler3DTransform(), sitk.CenteredTransformInitializerFilter.MOMENTS)
    else:
        init = sitk.CenteredTransformInitializer(fixed, moving, sitk.Euler3DTransform(),
                                                 sitk.CenteredTransformInitializerFilter.GEOMETRY)
    rigid = run(init)
    if kind == "rigid":
        return rigid
    aff = sitk.AffineTransform(3)
    r = rigid.Downcast() if hasattr(rigid, "Downcast") else rigid
    if isinstance(r, sitk.CompositeTransform):
        r = r.GetNthTransform(r.GetNumberOfTransforms() - 1)
        r = r.Downcast() if hasattr(r, "Downcast") else r
    aff.SetMatrix(r.GetMatrix())
    aff.SetTranslation(r.GetTranslation())
    aff.SetCenter(r.GetCenter())
    return run(aff)


def compare(a, b, kind):
    """a, b: (image, brain, lesion) at 2 mm. Returns score and supporting measures."""
    (fi, fb, fs), (mi, mb, ms) = a, b
    if kind == "none" and not same_grid(fi, mi):
        kind = "rigid"
    if kind == "none":
        T = sitk.Transform()
    else:
        T = register(fi, mi, fb, kind, mmask=mb)
    wi = sitk.Resample(mi, fi, T, sitk.sitkLinear, 0)
    wb = sitk.Resample(mb, fi, T, sitk.sitkNearestNeighbor, 0)
    ws = sitk.Resample(ms, fi, T, sitk.sitkNearestNeighbor, 0)
    A, B = sitk.GetArrayFromImage(fi), sitk.GetArrayFromImage(wi)
    FB, WB = sitk.GetArrayFromImage(fb) > 0, sitk.GetArrayFromImage(wb) > 0
    FS, WS = sitk.GetArrayFromImage(fs) > 0, sitk.GetArrayFromImage(ws) > 0
    m = FB & WB
    S = float(np.corrcoef(A[m], B[m])[0, 1]) if m.sum() > 100 else np.nan
    dice = lambda x, y: 2 * (x & y).sum() / max(x.sum() + y.sum(), 1)  # noqa: E731
    def cen(x):
        idx = np.argwhere(x)
        return None if len(idx) == 0 else np.array(fi.TransformContinuousIndexToPhysicalPoint(
            [float(v) for v in idx.mean(0)[::-1]]))
    ca, cb = cen(FS), cen(WS)
    return dict(S=S, brain_dice=float(dice(FB, WB)), lesion_dice=float(dice(FS, WS)),
                centroid_mm=float(np.linalg.norm(ca - cb)) if ca is not None and cb is not None else np.nan,
                transform=T)


def scans_of(key, man, fu=None):
    """list of (label, t1c, brain, seg) paths for a cohort:key"""
    coh, k = key.split(":", 1)
    if fu is not None:
        return [fu]
    g = man[(man.cohort == coh) & (man.patient_key.astype(str) == k)]
    return [(r.scan_id, DATA / r.t1c, (DATA / r.brain_mask) if isinstance(r.brain_mask, str) and r.brain_mask else None,
             DATA / r.expert_mask) for r in g.itertuples()]


def job(args):
    """args: (pair_id, kind, scans_a, scans_b, png) -> best score over scan combinations"""
    sitk.ProcessObject.SetGlobalDefaultNumberOfThreads(1)
    pid, kind, sa, sb, png = args
    best = None
    try:
        for x, y in product(sa, sb):
            fixed, moving = (y, x) if kind == "affine" and x[0].startswith(PDGM) else (x, y)   # atlas (ALPTDG) fixed
            r = compare(prep(*fixed[1:]), prep(*moving[1:]), kind)
            r.update(scan_a=fixed[0], scan_b=moving[0])
            if best is None or (r["S"] == r["S"] and (best["S"] != best["S"] or r["S"] > best["S"])):
                best = r
        if png and best is not None:
            draw(best, sa + sb, png)
        best.pop("transform", None)
        return dict(pair_id=pid, ok=True, **best)
    except Exception as e:  # noqa: BLE001
        return dict(pair_id=pid, ok=False, error=f"{type(e).__name__}: {e}", S=np.nan)


def draw(best, scans, png):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    look = {s[0]: s for s in scans}
    a, b = prep(*look[best["scan_a"]][1:]), prep(*look[best["scan_b"]][1:])
    wi = sitk.Resample(b[0], a[0], best["transform"], sitk.sitkLinear, 0)
    A, B, L = sitk.GetArrayFromImage(a[0]), sitk.GetArrayFromImage(wi), sitk.GetArrayFromImage(a[2]) > 0
    c = np.argwhere(L).mean(0).astype(int) if L.any() else np.array(A.shape) // 2
    f, ax = plt.subplots(3, 3, figsize=(9, 9))
    for i, sl in enumerate([(c[0], slice(None), slice(None)), (slice(None), c[1], slice(None)),
                            (slice(None), slice(None), c[2])]):
        x, y = A[sl], B[sl]
        cb = np.where((np.indices(x.shape).sum(0) // 8) % 2 == 0, x, y)
        for j, (im, t) in enumerate([(x, best["scan_a"]), (y, best["scan_b"] + " (registered)"), (cb, "checkerboard")]):
            ax[i, j].imshow(np.flipud(im), cmap="gray", vmin=-2, vmax=3)
            ax[i, j].set_title(t, fontsize=7)
            ax[i, j].axis("off")
    f.suptitle(f"S = {best['S']:.3f}  brain Dice {best['brain_dice']:.2f}  lesion Dice {best['lesion_dice']:.2f}  "
               f"centroid {best['centroid_mm']:.0f} mm", fontsize=9)
    f.tight_layout()
    f.savefig(png, dpi=70)
    plt.close(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    quick = ap.parse_args().quick
    C = cfg("dupcheck.yaml")
    rng = random.Random(C["calibration"]["seed"])
    man = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    links = pd.read_csv(FROZEN / "patient_links.csv", dtype=str)
    sus = pd.read_csv(FROZEN / "suspected_links.csv", dtype=str)
    sus = sus[~sus.reason.str.contains("same BraTS patient")].reset_index(drop=True)
    have_pdgm = (DATA / PDGM).exists() and any((DATA / PDGM).glob("*_nifti/*_T1c.nii.gz"))
    def have(k):                       # every scan of the identifier has its T1c and lesion mask on disk
        s_ = scans_of(k, man)
        return bool(s_) and all(x[1].exists() and x[3].exists() for x in s_)
    ptype = lambda a, b: "AA" if a.startswith(ALP) and b.startswith(ALP) else (  # noqa: E731
        "PP" if a.startswith(PDGM) and b.startswith(PDGM) else "PA")
    KIND = {"AA": "none", "PP": "rigid", "PA": "affine"}
    pdir = out("duplicates/png", dir=True)
    jobs, meta = [], {}
    for i, r in sus.iterrows():
        t = ptype(r.key_a, r.key_b)
        pid = f"suspected_{i:02d}"
        meta[pid] = dict(set="suspected", type=t, key_a=r.key_a, key_b=r.key_b, checked=have(r.key_a) and have(r.key_b))
        if meta[pid]["checked"]:
            jobs.append((pid, KIND[t], scans_of(r.key_a, man), scans_of(r.key_b, man),
                         str(pdir / f"{r.key_a.split(':')[1]}__{r.key_b.split(':')[1]}.png")))
    # calibration: identifiers linked or suspected are not used as "different patients"
    involved = set(sus.key_a) | set(sus.key_b) | {"UCSF-PDGM:" + x for x in links.pdgm_key} | \
        {"UCSF-ALPTDG:" + x for x in links.alptdg_key} | {"UCSF-ALPTDG:PID0202", "UCSF-ALPTDG:PID0203"}
    A = sorted(k for k in {f"{ALP}:{k}" for k in man[man.cohort == ALP].patient_key} - involved if have(k))
    P = sorted(k for k in {f"{PDGM}:{k}" for k in man[man.cohort == PDGM].patient_key} - involved if have(k))
    nd = dict(C["calibration"]["different_patient"])
    n_same_aa = 150
    if quick:
        nd = {k: min(v, 20) for k, v in nd.items()}
        n_same_aa = 10
    for n in range(min(n_same_aa, len(A))):                # same patient AA: time 1 vs time 2
        k = A[n * len(A) // n_same_aa] if len(A) >= n_same_aa else A[n]
        s = scans_of(k, man)
        if len(s) >= 2:
            pid = f"sameAA_{n:03d}"
            meta[pid] = dict(set="same", type="AA", key_a=k, key_b=k, checked=True)
            jobs.append((pid, "none", [s[0]], [s[1]], None))
    for n in range(nd["AA"] if len(A) >= 2 else 0):
        a, b = rng.sample(A, 2)
        pid = f"diffAA_{n:03d}"
        meta[pid] = dict(set="different", type="AA", key_a=a, key_b=b, checked=True)
        jobs.append((pid, "none", scans_of(a, man), scans_of(b, man), None))
    if have_pdgm:
        for n, fu in enumerate(sorted((DATA / PDGM).glob("UCSF-PDGM-*_FU*_nifti"))):      # same patient PP
            case = fu.name.replace("_nifti", "")
            base = case.split("_")[0]
            f = (case, fu / f"{case}_T1c.nii.gz", fu / f"{case}_brain_segmentation.nii.gz",
                 fu / f"{case}_tumor_segmentation.nii.gz")
            if f[1].exists() and f[3].exists() and have(f"{PDGM}:{base}"):
                pid = f"samePP_{n:02d}"
                meta[pid] = dict(set="same", type="PP", key_a=f"{PDGM}:{base}", key_b=case, checked=True)
                jobs.append((pid, "rigid", scans_of(f"{PDGM}:{base}", man), [f], None))
        for n, r in enumerate(links.itertuples()):                                       # same patient PA
            a, b = f"{PDGM}:{r.pdgm_key}", f"{ALP}:{r.alptdg_key}"
            if quick and n >= 10:
                break
            if have(a) and have(b):
                pid = f"samePA_{n:02d}"
                meta[pid] = dict(set="same", type="PA", key_a=a, key_b=b, checked=True)
                jobs.append((pid, "affine", scans_of(a, man), scans_of(b, man), None))
        for n in range(nd["PP"] if len(P) >= 2 else 0):
            a, b = rng.sample(P, 2)
            pid = f"diffPP_{n:03d}"
            meta[pid] = dict(set="different", type="PP", key_a=a, key_b=b, checked=True)
            jobs.append((pid, "rigid", scans_of(a, man), scans_of(b, man), None))
        for n in range(nd["PA"] if P and A else 0):
            a, b = rng.choice(P), rng.choice(A)
            pid = f"diffPA_{n:03d}"
            meta[pid] = dict(set="different", type="PA", key_a=a, key_b=b, checked=True)
            jobs.append((pid, "affine", scans_of(a, man), scans_of(b, man), None))
    print(f"{len(jobs)} comparisons ({sum(1 for j in jobs if j[0].startswith('suspected'))} suspected)", flush=True)
    with ProcessPoolExecutor(JOBS) as ex:
        res = list(ex.map(job, jobs, chunksize=1))
    R = pd.DataFrame(res).merge(pd.DataFrame([dict(pair_id=k, **v) for k, v in meta.items()]), on="pair_id", how="right")
    cal = R[R.set != "suspected"]
    cal.to_csv(out("duplicates/calibration.csv"), index=False)

    rows = []
    for _, r in R[R.set == "suspected"].iterrows():
        d = dict(r)
        if not r.checked or not r.get("ok", False) or r.S != r.S:
            d.update(decision="uncertain (not checked: kept merged)" if not r.checked else "uncertain (comparison failed: kept merged)")
            rows.append(d)
            continue
        null = cal[(cal.set == "different") & (cal.type == r.type)].S.dropna().to_numpy()
        same = cal[(cal.set == "same") & (cal.type == r.type)].S.dropna().to_numpy()
        same_lo = np.quantile(same, 0.01) if len(same) >= 20 else (same.min() if len(same) else np.nan)
        d.update(null_n=len(null), null_max=null.max() if len(null) else np.nan,
                 null_p99=np.quantile(null, 0.99) if len(null) else np.nan, null_frac_ge=(null >= r.S).mean() if len(null) else np.nan,
                 same_n=len(same), same_low=same_lo, same_median=np.median(same) if len(same) else np.nan)
        if len(null) and r.S > null.max():
            d["decision"] = "confirmed"
        elif len(null) and r.S <= d["null_p99"] and same_lo == same_lo and r.S < same_lo:
            d["decision"] = "rejected"
        else:
            d["decision"] = "uncertain (kept merged)"
        rows.append(d)
    S = pd.DataFrame(rows)
    S.to_csv(out("duplicates/pairs.csv"), index=False)
    S[S.decision == "rejected"][["key_a", "key_b"]].to_csv(out("duplicates/rejected_links.csv"), index=False)

    # groups: the 2 ALPTDG pairs and the PDGM groups (identifiers connected by suspected or mapping links)
    from radiogenomics.splits import UnionFind
    uf = UnionFind()
    for r in S.itertuples():
        uf.union(r.key_a, r.key_b)
    for r in links.itertuples():
        a, b = f"{PDGM}:{r.pdgm_key}", f"{ALP}:{r.alptdg_key}"
        if a in uf.p or b in uf.p:
            uf.union(a, b)
    groups = {}
    for k in list(uf.p):
        groups.setdefault(uf.find(k), set()).add(k)
    G = []
    for root, ks in groups.items():
        e = S[S.key_a.isin(ks) | S.key_b.isin(ks)]
        uf2 = UnionFind()
        for k in ks:
            uf2.find(k)
        for r in e.itertuples():
            if r.decision != "rejected":
                uf2.union(r.key_a, r.key_b)
        for r in links.itertuples():
            a, b = f"{PDGM}:{r.pdgm_key}", f"{ALP}:{r.alptdg_key}"
            if a in ks and b in ks:
                uf2.union(a, b)
        parts = len({uf2.find(k) for k in ks})
        n_pdgm = sum(k.startswith(PDGM) for k in ks)
        G.append(dict(group=" + ".join(sorted(x.split(":")[1] for x in ks)), n_ids=len(ks), n_pdgm_ids=n_pdgm,
                      kind="PDGM group (>= 2 PDGM IDs)" if n_pdgm >= 2 else ("ALPTDG pair" if n_pdgm == 0 else "PDGM-ALPTDG"),
                      links=len(e), decisions="; ".join(f"{r.key_a.split(':')[1]}~{r.key_b.split(':')[1]}: {r.decision}"
                                                        for r in e.itertuples()),
                      patients_after=parts))
    G = pd.DataFrame(G)
    G = G.sort_values(["kind", "group"]) if len(G) else G
    G.to_csv(out("duplicates/groups.csv"), index=False)
    # protocol v6 targets: the 2 ALPTDG pairs and the PDGM suspected groups, each decided (confirmed / rejected) or not
    tgt = S[(S.type == "AA") | (S.type == "PP")] if len(S) else S
    undecided = tgt[~tgt.decision.isin(["confirmed", "rejected"])] if len(tgt) else tgt
    n_pdgm_groups = int((G.kind == "PDGM group (>= 2 PDGM IDs)").sum()) if len(G) else 0
    summary = dict(alptdg_pairs=int((S.type == "AA").sum()) if len(S) else 0,
                   pdgm_pdgm_links=int((S.type == "PP").sum()) if len(S) else 0, pdgm_groups=n_pdgm_groups,
                   targets_undecided=len(undecided), quick=quick,
                   confirmed=int((S.decision == "confirmed").sum()) if len(S) else 0,
                   rejected=int((S.decision == "rejected").sum()) if len(S) else 0)
    import json
    out("duplicates/summary.json").write_text(json.dumps(summary, indent=1))

    cs = cal.groupby(["type", "set"]).S.describe()[["count", "min", "50%", "max"]].reset_index()
    cs.insert(2, "p99", cal.groupby(["type", "set"]).S.quantile(0.99).values)
    show = S[["key_a", "key_b", "type", "S", "brain_dice", "lesion_dice", "centroid_mm", "null_max", "same_low",
              "decision"]].copy() if len(S) else S
    write_md(out("reports/03_duplicates.md"), [
        "# 3. Suspected duplicate identifiers: image comparison", "",
        "Rule (configs/dupcheck.yaml, fixed before the run): S = correlation of the T1c intensities inside the brain "
        "after registration (none for ALPTDG-ALPTDG: same atlas grid; rigid PDGM-PDGM; affine PDGM-ALPTDG). "
        "Confirmed if S is above every different-patient pair; rejected if S is within the different-patient range "
        "(<= 99th percentile) and below the same-patient range; otherwise uncertain and kept merged.",
        f"PDGM images available: {have_pdgm}." + (" QUICK MODE (local test): reduced calibration." if quick else ""),
        "", f"Protocol v6 targets: ALPTDG PID0063 / PID0138 and PID0098 / PID0099 ({summary['alptdg_pairs']} pairs), "
        f"{summary['pdgm_pdgm_links']} PDGM-PDGM links forming {n_pdgm_groups} PDGM groups; not decided (uncertain, kept "
        f"merged): {len(undecided)}. Confirmed {summary['confirmed']}, rejected {summary['rejected']} (all pairs).",
        "", "## Calibration", ""] + md_table(cs) + [
        "", "## Suspected pairs", ""] + md_table(show) + ["", "## Groups (protocol v6: 2 ALPTDG pairs, 11 PDGM groups)",
        ""] + md_table(G) + ["", f"Rejected links: {(S.decision == 'rejected').sum() if len(S) else 0} "
        "(duplicates/rejected_links.csv). Images: duplicates/png/."])


if __name__ == "__main__":
    main()
