"""Fake cohorts for the local test (tests/local/README.md). Nothing here is used on Lambda.

  python tests/local/make_fake_data.py <test_folder> [--real-alptdg <folder>]  data, BraTS reference masks, model folder, configs
  python tests/local/make_fake_data.py <test_folder> --fake-masks  after step 2: fake automatic masks (M1, M2) for every
                                                                    scan except those in real_nnunet_scans.txt, which
                                                                    the real nnU-Net fold models segment

What it writes in <test_folder>:
  data/UCSF-PDGM     60 real PDGM patients (their real metadata rows, real ID formats) as small synthetic scans in the
                     TCIA layout, + 1 follow-up folder (must be excluded) + 1 case with a missing sequence (skipped)
  data/UCSF-ALPTDG   60 patients (PID0001-PID0060) x 2 time points in the layout of the real download (one folder per
                     patient, LPS, extra files to ignore) and its clinical workbook (real sheet / column names and
                     values): partial labels, unknown IDH, a mapping sheet with 3-digit PDGM IDs (12 links, 1 with a
                     conflicting genotype, 2 ALPTDG -> 1 PDGM, 1 ALPTDG -> 2 PDGM); one scan whose FLAIR is stored in
                     a different orientation. With --real-alptdg, patient PID0002 is the real one from the zip
  brats_labels       fake BraTS 2024 reference masks planted for every patient-level provenance status (brats()),
                     a duplicate patient (two IDs, one BraTS patient), 1 copy changed by a few voxels, 20 unrelated
  clinical fields    sex, age, survival, MGMT index of linked ALPTDG patients agree with their PDGM partner (as in
                     the real tables); ALPTDG PID0015 is planted as an unlinked duplicate of a PDGM patient (audit dups)
  models/nnunet_v1   plans/dataset/splits of the project + links to the five real checkpoints on this Mac
  configs            test copies of the configs (paths -> this folder, CPU, small crops, short training)
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd
import yaml
from scipy import ndimage

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))
from radiogenomics.labels import resolve, subtype  # noqa: E402

MIRROR = Path.home() / ("DGX_amel_mirror_20261019/brats_v2_full/nnunet_data/nnUNet_results/Dataset902_BraTS2024Post/"
                        "nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres")
PDGM_SHAPE, ALP_SHAPE = (72, 80, 64), (80, 80, 64)
LPS = np.diag([-1.0, -1.0, 1.0, 1.0])          # PDGM files written in LPS (tests the re-orientation to RAS)
RAS = np.eye(4)


def scan(shape, rng, cls, post, rel=None):
    """4 sequences (int16) + label map with unified labels 1 NETC, 2 SNFH, 3 ET, 4 RC (0 elsewhere). rel: lesion
    position relative to the centre (fraction of the shape, RAS); the same rel for the scans of one person"""
    g = np.indices(shape).astype(np.float32)
    c = np.array(shape, np.float32) / 2
    brain = (((g - c[:, None, None, None]) / (0.42 * np.array(shape))[:, None, None, None]) ** 2).sum(0) <= 1
    rel = rng.uniform(-0.15, 0.15, 3) if rel is None else np.asarray(rel)
    tc = c + rel * np.array(shape)
    r = rng.uniform(9, 14)
    d = np.sqrt((((g - tc[:, None, None, None]) * rng.uniform(0.85, 1.15, 3)[:, None, None, None]) ** 2).sum(0))
    has_et = rng.random() < {0: 0.9, 1: 0.3, 2: 0.45}.get(cls, 0.6)
    seg = np.zeros(shape, np.uint8)
    seg[d < r] = 2
    if has_et:
        seg[d < 0.6 * r] = 3
        seg[d < 0.35 * r] = 1
    else:
        seg[d < 0.5 * r] = 1
    if post:
        cc = tc + rng.normal(0, 1, 3) / 1.7 * 0.7 * r
        seg[np.sqrt(((g - cc[:, None, None, None]) ** 2).sum(0)) < 0.5 * r] = 4
    seg[~brain] = 0
    base = {"t1n": 400, "t1c": 420, "t2w": 600, "t2f": 500}
    add = {  # intensity change per label (NETC, SNFH, ET, RC)
        "t1n": [-80, -40, 0, -200], "t1c": [-100, -30, 400, -200],
        "t2w": [500, 300, 150, 700], "t2f": [-50 if cls == 1 else 250, 250, 150, -300]}  # astrocytoma: T2-FLAIR mismatch
    vols = {}
    for s in base:
        v = base[s] + 40 * ndimage.gaussian_filter(rng.normal(size=shape), 2) / 0.05
        for lab, a in enumerate(add[s], start=1):
            v[seg == lab] += a
        v = np.clip(v, 1, None)
        v[~brain] = 0
        vols[s] = v.astype(np.int16)
    return vols, seg, brain


def save(a, affine, path):
    """write the array given in RAS voxel order with the given affine (LPS: flip x and y so that the world
    positions are those of the RAS array)"""
    a = np.asarray(a)
    if affine[0, 0] < 0:
        a = a[::-1, ::-1]
        affine = affine.copy()
        affine[:3, 3] = [a.shape[0] - 1, a.shape[1] - 1, 0]
    nib.save(nib.Nifti1Image(np.ascontiguousarray(a), affine), str(path))


def pdgm(T, rng):
    meta = pd.read_csv(PROJECT / "data_metadata/UCSF-PDGM-metadata_v5.csv", encoding="latin-1")
    base = meta[~meta.ID.str.contains("_FU")].copy()
    base["cls"] = [subtype(*resolve(r["Final pathologic diagnosis (WHO 2021)"], r.IDH, r["1p/19q"]))[0]
                   for _, r in base.iterrows()]
    pick = pd.concat([base[base.cls == 0].sample(30, random_state=1), base[base.cls == 1].sample(20, random_state=1),
                      base[base.cls == 2].sample(10, random_state=1)])
    if "PID1877" not in set(pick.ID):           # patient with a follow-up scan
        pick = pd.concat([pick.iloc[1:], base[base.ID == "PID1877"]])
    root = T / "data/UCSF-PDGM"
    out = []
    for i, (_, r) in enumerate(pick.iterrows()):
        n = int(r.ID.split("-")[-1])
        case = f"UCSF-PDGM-{n:04d}"
        d = root / f"{case}_nifti"
        d.mkdir(parents=True, exist_ok=True)
        rel = rng.uniform(-0.15, 0.15, 3)
        vols, seg, brain = scan(PDGM_SHAPE, rng, int(r.cls), post=False, rel=rel)
        pdgm_seg = np.select([seg == 1, seg == 2, seg == 3], [1, 2, 4], 0).astype(np.uint8)  # PDGM labels 1, 2, 4
        for s, f in [("t1n", "T1"), ("t1c", "T1c"), ("t2w", "T2"), ("t2f", "FLAIR")]:
            if i == 5 and s == "t2w":
                continue                                    # one case with a missing sequence: skipped by step 2
            save(vols[s], LPS, d / f"{case}_{f}.nii.gz")
        save(pdgm_seg, LPS, d / f"{case}_tumor_segmentation.nii.gz")
        save(brain.astype(np.uint8), LPS, d / f"{case}_brain_segmentation.nii.gz")
        out.append(dict(id=r.ID, key=case, cls=int(r.cls), sex=r.Sex, age=r["Age at MRI"],
                        dead=r["1-dead 0-alive"], os=pd.to_numeric(r.OS, errors="coerce"),
                        mgmti=pd.to_numeric(r["MGMT index"], errors="coerce"), rel=rel, complete=(i != 5)))
    fu = root / "PID1877_FU003d_nifti"                 # follow-up scan: excluded by step 2
    fu.mkdir(parents=True, exist_ok=True)
    vols, seg, brain = scan(PDGM_SHAPE, rng, 0, post=False)
    for s, f in [("t1n", "T1"), ("t1c", "T1c"), ("t2w", "T2"), ("t2f", "FLAIR")]:
        save(vols[s], LPS, fu / f"PID1877_FU003d_{f}.nii.gz")
    keep = set(pick.ID) | {"PID1877_FU003d"}
    meta[meta.ID.isin(keep)].to_csv(root / "UCSF-PDGM-metadata_v5.csv", index=False, encoding="latin-1")
    return pd.DataFrame(out)


# fake ALPTDG patients PID0001-PID0060 in the real table's vocabulary (WHO 2021 Diagnosis, IDH mut/WT, 1p19q codel/intact)
NA = None
ALP_TYPES = ([("Glioblastoma", "WT", NA)]                           # PID0001: linked to a codeleted PDGM patient: conflict
             + [("Oligodendroglioma", "mut", "codel")]             # PID0002: the real patient's row (real images if given)
             + [("Glioblastoma", "WT", NA)] * 19
             + [("IDH WT Astrocytoma", "WT", NA)] * 2
             + [("IDH mut Astrocytoma", "mut", "intact")] * 16
             + [("Oligodendroglioma", "mut", "codel")] * 11
             + [("IDH mut NOS", "mut", NA)] * 4                    # partial label (no 1p/19q)
             + [("Gliosarcoma", "WT", NA)]
             + [("Glioma NOS", NA, NA)] * 2                        # PID0056-PID0057: both mapped to one PDGM wildtype patient
             + [("Glioma NOS", NA, "intact")]                      # PID0058: no IDH, no link: excluded
             + [("Other", NA, NA)]                                 # PID0059: mapped to two PDGM wildtype patients
             + [("Other", NA, NA)])                                # PID0060: excluded
TABLE = "UCSF_PostopGlioma_Table S1 R1 V5.0_UNBLINDED_FINAL.xlsx"
DUP_ALP = 15          # unlinked ALPTDG wildtype patient planted as a duplicate of an unlinked PDGM patient (audit dups)
ALP_FILES = [("t1n", "t1"), ("t1c", "t1ce"), ("t2w", "t2"), ("t2f", "flair")]


def alptdg(T, rng, pd_rows, real=None):
    """layout of UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip: one folder per patient (PID0001/) with
    <id>_time{1,2}_{flair,t1,t1ce,t2,seg}.nii.gz + files the pipeline must ignore (<id>_time1_t1ce-t1, <id>_{flair,t1ce}
    _subtraction[_seg]), images in LPS; the clinical workbook with the real sheet and column names. real: folder with
    the real patient PID0002 (from the zip), used instead of fake images for that patient"""
    root = T / "data/UCSF-ALPTDG"
    root.mkdir(parents=True, exist_ok=True)
    clin, scans, maps, ref = [], [], [], {}
    by_cls = {c: list(pd_rows[pd_rows.cls == c].id) for c in (0, 1, 2)}
    n_link = {0: 5, 1: 4, 2: 3}
    info = pd_rows.set_index("id")
    linked_ids = set()
    for p, (dx, idh, cod) in enumerate(ALP_TYPES, start=1):
        sid = 100000 + p
        cls = subtype(*resolve(dx, idh, cod))[0]
        link = []
        if p == 1:
            link = [by_cls[2].pop()]                        # wildtype in ALPTDG, codeleted in PDGM: conflict
        elif p in (56, 57):
            link = [by_cls[0][-1]]                          # two ALPTDG patients -> one PDGM patient
        elif p == 59:
            link = [by_cls[0][-2], by_cls[0][-3]]           # one ALPTDG patient -> two PDGM patients
        elif cls in n_link and n_link[cls] > 0 and p > 2:
            link = [by_cls[cls].pop(0)]
            n_link[cls] -= 1
        maps += [(sid, "UCSF-PDGM-%03d" % int(x.split("-")[-1])) for x in link]   # 3 digits, as in the real sheet
        linked_ids |= set(link)
        partner = link[0] if link else None
        if p == DUP_ALP:   # planted duplicate: an unlinked, deceased, complete PDGM wildtype patient, not in the sheet
            partner = next(x for x in pd_rows[(pd_rows.cls == 0) & (pd_rows.dead == 1) & pd_rows.complete
                                               & (pd_rows.os > 400)].id if x not in linked_ids and x not in
                           by_cls[0][-3:])                  # by_cls[0][-3:]: linked later (PID0056, PID0057, PID0059)
            (T / "planted_duplicate.txt").write_text(f"UCSF-ALPTDG:{sid} {partner}\n")
        if partner is not None:   # the same person: sex, age, survival, MGMT index and lesion position agree
            q = info.loc[partner]
            hi = 900 if not (q.dead == 1 and np.isfinite(q.os)) else int(max(101, min(900, q.os - 60)))
            days = int(rng.integers(100, hi))      # scan 1 before the death: survival comparable
            sex, age, rel = q.sex, int(q.age) + int(round(days / 365.25)), q.rel
            death = -(q.os - days) if q.dead == 1 and np.isfinite(q.os) and q.os > days + 30 else np.nan
            mgmti = q.mgmti
        else:
            days, sex, age = int(rng.integers(100, 3000)), rng.choice(["Male", "Female"]), int(rng.integers(25, 80))
            death, mgmti, rel = np.nan, np.nan, None
        d = root / str(sid)
        if p == 2 and real is not None:
            shutil.copytree(real, d, dirs_exist_ok=True)
        else:
            d.mkdir(exist_ok=True)
            for tp in (1, 2):
                case = f"{sid}_time{tp}"
                vols, seg, _ = scan(ALP_SHAPE, rng, cls if cls is not None else 0, post=True, rel=rel)
                for s, f in ALP_FILES:
                    save(vols[s], RAS if (p == 3 and tp == 1 and s == "t2f") else LPS, d / f"{case}_{f}.nii.gz")
                save(seg, LPS, d / f"{case}_seg.nii.gz")
                save(vols["t1c"] - vols["t1n"], LPS, d / f"{case}_t1ce-t1.nii.gz")
                ref[f"{sid}_time{tp}"] = seg
            for f in ("flair_subtraction", "flair_subtraction_seg", "t1ce_subtraction", "t1ce_subtraction_seg"):
                save(np.zeros(ALP_SHAPE, np.int16), LPS, d / f"{sid}_{f}.nii.gz")
        clin.append({"SubjectID": sid, "Days from 1st surgery/DX  to 1st scan": days, "EOR at 1st SX": "STR",
                     "WHO 2021 Diagnosis": dx, "Grade": rng.choice([2.0, 3.0, 4.0]),
                     "MGMT": rng.choice(["positive", "unmethylated", None]), "MGMT methylation index": mgmti,
                     "IDH": idh, "1p19q": cod, "ATRX": None, "Days from death to 1st scan": death,
                     "Days from 1st scan to 2nd scan": float(rng.integers(40, 200)),
                     "Days from 1st scan to 1st RT start (neg = RT first)": float(rng.choice([-300, -150, 60, np.nan])),
                     "1st Chemo type": rng.choice(["TMZ", "TMZ and Optune", None]),
                     "Days from 1st chemo start to 1st scan": float(rng.choice([200, 90, -30, np.nan])),
                     "On tx at 1st scan (c = chemo, rt, n = none)": rng.choice(["c", "n", "rt"]),
                     "On tx at 2nd scan (c = chemo, rt, n = none)": rng.choice(["c", "n"]),
                     "Number of surgeries": int(rng.integers(1, 4))})
        for tp in (1, 2):
            scans.append({"SubjectID": sid, "Timepoint": tp, "Full ID": f"{sid}_time{tp}", "WHO 2021 Diagnosis": dx,
                          "Patient Sex": sex, "Patient Age": age})
    with pd.ExcelWriter(root / TABLE) as w:
        pd.DataFrame(scans).to_excel(w, sheet_name="UCSF-LPTDG", index=False)
        pd.DataFrame(clin).to_excel(w, sheet_name="Clinical Info", index=False)
        pd.DataFrame({"SubjectID": [c["SubjectID"] for c in clin],
                      "TRAIN/TEST": ["TEST" if i % 6 == 0 else "TRAIN" for i in range(len(clin))]}).to_excel(
            w, sheet_name="TrainTestSplit", index=False)
        pd.DataFrame(maps, columns=["UCSF-LPTDG ID", "UCSF-PDGM ID"]).to_excel(w, sheet_name="UCSF-PDGM Mapping",
                                                                              index=False)
    return ref


def brats(T, rng, ref):
    """fake BraTS 2024 reference masks = copies of fake ALPTDG expert masks under real BraTS IDs of the segmentation
    models' splits, planted so that every provenance status occurs (BraTS-GLI-XXXXX-YYY: XXXXX = patient):
      A clean_fold     PID0010 time 1 and 2 -> the two cases of one BraTS patient, both in the validation set of fold k
      B no_clean_fold  PID0004 (linked: its PDGM scan inherits the status) -> two cases of one BraTS patient in two folds
      C no_clean_fold  PID0012 time 1 only -> one case whose sibling case (same BraTS patient) is in another fold
      D never_trained  PID0013 time 1 -> a BraTS ID in no training list
      E duplicate      PID0020 and PID0021 time 1 -> the two cases of one BraTS patient: the same person under two IDs
      F clean_fold     singles: time 1 of several patients -> BraTS patients with one case (one copy changed by a few
                       voxels: matched within 0.5%)
    plus 20 unrelated masks. Expected matches and statuses: expected_brats_overlap.csv, expected_provenance.csv"""
    import json
    from collections import defaultdict
    out = T / "brats_labels"
    out.mkdir(parents=True, exist_ok=True)
    sp = json.loads((PROJECT / "models/nnunet_v1/splits_final.json").read_text())
    val = {c: k for k, f in enumerate(sp) for c in f["val"]}
    byp = defaultdict(list)
    for c in sorted(val):
        byp[c.rsplit("-", 1)[0]].append(c)
    single = [v[0] for v in byp.values() if len(v) == 1]
    same = [v for v in byp.values() if len(v) == 2 and val[v[0]] == val[v[1]]]
    split = [v for v in byp.values() if len(v) == 2 and val[v[0]] != val[v[1]]]
    plant, prov = [], []                      # (case, brats_id, changed?), (key, status, oof)
    A, B, C, E = same[0], split[0], split[1], same[1]
    plant += [("PID0010_time1", A[0]), ("PID0010_time2", A[1])]
    prov.append(("UCSF-ALPTDG:PID0010", "clean_fold", f"M2:{val[A[0]]}"))
    plant += [("PID0004_time1", B[0]), ("PID0004_time2", B[1])]
    prov.append(("UCSF-ALPTDG:PID0004", "no_clean_fold", f"M2:{min(val[B[0]], val[B[1]])}"))
    plant += [("PID0012_time1", C[0])]
    prov.append(("UCSF-ALPTDG:PID0012", "no_clean_fold", f"M2:{min(val[C[0]], val[C[1]])}"))
    plant += [("PID0013_time1", "EXAM0003")]
    prov.append(("UCSF-ALPTDG:PID0013", "never_trained", "M1"))
    plant += [("PID0020_time1", E[0]), ("PID0021_time1", E[1])]
    prov.append(("UCSF-ALPTDG:PID0020", "clean_fold", f"M2:{val[E[0]]}"))
    for i, pid in enumerate([8, 9, 16, 17, 18, 19, 28, 29, 31, 32]):
        plant.append((f"1000{pid:02d}_time1", single[i]))
        prov.append((f"UCSF-ALPTDG:1000{pid:02d}", "clean_fold", f"M2:{val[single[i]]}"))
    expect = []
    for i, (case, bid) in enumerate(plant):
        s = ref[case].copy()
        if case == "PID0008_time1":                          # a few voxels changed: matched within 0.5%
            z = np.argwhere(s == 2)[:3]
            s[tuple(z.T)] = 0
        nib.save(nib.Nifti1Image(s, RAS), str(out / f"{bid}.nii.gz"))
        expect.append(dict(scan_id=f"UCSF-ALPTDG__{case}", brats_id=bid, val_fold=val.get(bid, -1)))
    for i in range(20):
        _, seg, _ = scan(ALP_SHAPE, rng, 0, post=True)
        nib.save(nib.Nifti1Image(seg, RAS), str(out / f"BraTS-GLI-9{i:04d}-100.nii.gz"))
    pd.DataFrame(expect).to_csv(T / "expected_brats_overlap.csv", index=False)
    pd.DataFrame(prov, columns=["key", "status", "oof_mask"]).to_csv(T / "expected_provenance.csv", index=False)


def model_folder(T):
    m = T / "models/nnunet_v1"
    m.mkdir(parents=True, exist_ok=True)
    for f in ("plans.json", "dataset.json", "splits_final.json"):
        shutil.copy(PROJECT / "models/nnunet_v1" / f, m / f)
    for k in range(5):
        src = MIRROR / f"fold_{k}" / "checkpoint_final.pth"
        if not src.exists():
            raise SystemExit(f"checkpoint not found: {src}")
        (m / f"fold_{k}").mkdir(exist_ok=True)
        dst = m / f"fold_{k}" / "checkpoint_final.pth"
        if not dst.exists():
            dst.symlink_to(src)


def configs(T):
    C = T / "configs"
    C.mkdir(parents=True, exist_ok=True)
    load = lambda n: yaml.safe_load((PROJECT / "configs" / n).read_text())  # noqa: E731
    p = load("paths.yaml")
    p["data_root"] = str(T / "data")
    p["nnunet"].update(model_folder=str(T / "models/nnunet_v1"), device="cpu", mirroring_tta=False)
    p["work"] = {k: str(T / v) for k, v in p["work"].items()}          # work/... -> <test>/work/...
    c = load("cohorts.yaml")                                            # unchanged: the real cohort entries
    pre = load("preprocessing.yaml")
    pre["crop"]["size"] = [32, 32, 32]                                  # CPU; 128^3 is checked by checks.py models128
    m = load("model.yaml")
    m["train"].update(epochs=1, batch_size=4, num_workers=2, val_every=1)
    e = load("experiments.yaml")
    e["statistics"]["bootstrap"] = 100
    for name, obj in [("paths.yaml", p), ("cohorts.yaml", c), ("preprocessing.yaml", pre), ("model.yaml", m),
                      ("experiments.yaml", e)]:
        (C / name).write_text("# LOCAL TEST copy (tests/local/make_fake_data.py), not used on Lambda\n"
                              + yaml.safe_dump(obj, sort_keys=False))


def fake_masks(T):
    """M1 and M2:0..4 for every manifest scan except those in real_nnunet_scans.txt: the expert mask (unified labels)
    with per-fold random dilation/erosion and 1-voxel shifts; M1 = majority vote. Written like nnU-Net's output (same
    file geometry as the scan's images)."""
    from radiogenomics.preprocess import parse_label_map, remap
    from radiogenomics.regions import morph_labels
    man = pd.read_csv(T / "work/manifest.csv")
    real = set((T / "real_nnunet_scans.txt").read_text().split())
    rng = np.random.default_rng(7)
    n = 0
    for _, r in man.iterrows():
        if r.scan_id in real:
            continue
        img = nib.load(r.expert_mask if Path(r.expert_mask).is_absolute() else T / "data" / r.expert_mask)  # data_root
        seg = remap(np.asanyarray(img.dataobj).astype(np.int16), parse_label_map(r.label_map))
        out = T / "work/masks" / r.scan_id
        out.mkdir(parents=True, exist_ok=True)
        folds = []
        for k in range(5):
            s = morph_labels(seg, rng, 2)
            s = np.roll(s, int(rng.integers(-1, 2)), axis=int(rng.integers(0, 3)))
            if k == 3 and rng.random() < 0.3:
                s[s == 3] = 1                               # some fold masks miss the enhancing tumour
            folds.append(s)
            nib.save(nib.Nifti1Image(s.astype(np.uint8), img.affine), str(out / f"M2_f{k}.nii.gz"))
        vote = np.stack([np.eye(5, dtype=np.uint8)[f] for f in folds]).sum(0).argmax(-1).astype(np.uint8)
        nib.save(nib.Nifti1Image(vote, img.affine), str(out / "M1_ens.nii.gz"))
        fg = np.any([f > 0 for f in folds], axis=0)       # probs.npz in the format of nnunet_masks.py (one-hot)
        idx = np.where(fg)
        lo = [max(0, int(i.min()) - 10) for i in idx]
        hi = [min(n, int(i.max()) + 11) for i, n in zip(idx, seg.shape)]
        sl = tuple(slice(a, b) for a, b in zip(lo, hi))
        prob = np.stack([np.stack([(f[sl] == c).astype(np.uint8) * 255 for c in (1, 2, 3, 4)]) for f in folds])
        np.savez_compressed(out / "probs.npz", prob=prob, box=np.array([lo, hi]), shape=np.array(seg.shape),
                            classes=np.array(["NETC", "SNFH", "ET", "RC"]), scale=255,
                            axis_order=np.array("NIfTI voxel order of M2_f<k>.nii.gz (nibabel, not re-oriented)"))
        n += 1
    print(f"fake automatic masks for {n} scans; left for the real nnU-Net models: {sorted(real)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("test_folder")
    ap.add_argument("--fake-masks", action="store_true")
    ap.add_argument("--configs-only", action="store_true", help="only rewrite <test_folder>/configs")
    ap.add_argument("--real-alptdg", help="folder with the real patient PID0002 (both time points), from the zip")
    a = ap.parse_args()
    T = Path(a.test_folder).expanduser().resolve()
    if a.fake_masks:
        return fake_masks(T)
    if a.configs_only:            # refresh the test configs after a config change, keep data and work/
        return configs(T)
    if T.exists() and any(T.iterdir()) and not (T / ".paper2_local_test").exists():
        raise SystemExit(f"{T} exists and is not a test folder; choose an empty or new folder")
    for sub in ("data", "work", "brats_labels", "configs"):
        shutil.rmtree(T / sub, ignore_errors=True)
    T.mkdir(parents=True, exist_ok=True)
    (T / ".paper2_local_test").touch()
    rng = np.random.default_rng(2026)
    pd_rows = pdgm(T, rng)
    real = Path(a.real_alptdg) if a.real_alptdg else None
    ref = alptdg(T, rng, pd_rows, real)
    brats(T, rng, ref)
    model_folder(T)
    configs(T)
    complete = [d.name.replace("_nifti", "") for d in sorted((T / "data/UCSF-PDGM").glob("UCSF-PDGM-????_nifti"))
                if len(list(d.glob("*_T2.nii.gz")))]
    # segmented by the real fold models: one PDGM scan, the ALPTDG scan whose FLAIR has another orientation, and the
    # real ALPTDG scan (if given)
    real_scans = [f"UCSF-PDGM__{complete[0]}", "UCSF-ALPTDG__PID0003_time1"] + (["UCSF-ALPTDG__PID0002_time1"]
                                                                              if real is not None else [])
    (T / "real_nnunet_scans.txt").write_text("\n".join(real_scans) + "\n")
    print(f"test data in {T}: {len(pd_rows)} PDGM patients, {len(ALP_TYPES)} ALPTDG patients x 2 time points"
          + (f" (PID0002: real images from {real})" if real is not None else ""))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    main()
