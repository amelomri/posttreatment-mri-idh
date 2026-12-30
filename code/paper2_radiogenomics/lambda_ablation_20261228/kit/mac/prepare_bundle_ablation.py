"""Inputs of the ablation campaign (Mac only; no Lambda, no network). Copies the 8 development files of the Gates 1-2
bundle UNCHANGED (~/paper2_gate12_bundle/inputs; the amendment bundle holds the same bytes) into
~/paper2_ablation_bundle/inputs/ and checks that the bundle holds development data only:
  - every file byte-identical to the Gates 1-2 bundle (SHA-256), and to the amendment bundle;
  - splits_v2.json = the frozen split v2 (SHA-256); it holds patient identifiers only (folds + the held-out list that
    the loaders use to REFUSE those patients), no label, no image;
  - every table: only patients of the 5 development folds, no held-out patient; 189 patients, 380 examinations,
    94 segmentation-eligible patients; dev_scans.csv has no label column;
  - SHA256SUMS_dev_data: only the 380 x 5 development images and expert masks of dev_scans.csv (UCSF-ALPTDG), no PDGM,
    no UCSD-PTGBM, no other cohort;
  - nnunet_sha256.txt: the 5 nnU-Net checkpoints (no patient data).
Prints counts only, never a patient identifier. Writes <bundle>/BUNDLE_CHECK.md. The frozen amendment, the lock and
SHA256SUMS_inputs are added by mac/freeze_ablation.sh.
  ~/venvs/gate12/bin/python -I -B prepare_bundle_ablation.py
"""
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

H = Path.home()
SRC = H / "paper2_gate12_bundle/inputs"
ALSO = H / "paper2_amend_bundle/inputs"
OUT = H / "paper2_ablation_bundle"
FILES = ["dev_scans.csv", "labels_dev.csv", "ages_dev.csv", "eligibility_dev.csv", "gate0_oof_alptdg.csv",
         "splits_v2.json", "nnunet_sha256.txt", "SHA256SUMS_dev_data"]
SPLIT_SHA = "70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2"
IMG = ["t1n", "t1c", "t2w", "t2f", "expert_mask"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def main():
    I = OUT / "inputs"
    I.mkdir(parents=True, exist_ok=True)
    res = []                                   # (check, ok, detail)

    def ok(name, cond, detail=""):
        res.append((name, bool(cond), detail))

    # ---- 1. copy, byte-identical
    for f in FILES:
        if (I / f).exists() and sha(I / f) == sha(SRC / f):
            pass
        else:
            shutil.copyfile(SRC / f, I / f)
        s = sha(I / f)
        ok(f"{f}: same SHA-256 as the Gates 1-2 bundle", s == sha(SRC / f) == sha(ALSO / f), s)
    # ---- 2. split
    sp = json.loads((I / "splits_v2.json").read_text())
    ok("splits_v2.json = frozen split v2", sha(I / "splits_v2.json") == SPLIT_SHA)
    fold_of = {p: k for k, f in enumerate(sp["folds"]) for p in f}
    held = set(sp["heldout"])
    ids_only = all(isinstance(x, str) for x in sp["heldout"]) and all(isinstance(x, str) for f in sp["folds"] for x in f)
    ok("splits_v2.json holds patient identifiers only (no label)", ids_only,
       f"keys {sorted(sp)}; {len(fold_of)} development patients in 5 folds; {len(held)} held-out identifiers (used to refuse them)")
    ok("development folds and held-out list are disjoint", not (set(fold_of) & held))
    # ---- 3. tables
    S = pd.read_csv(I / "dev_scans.csv")
    L = pd.read_csv(I / "labels_dev.csv")
    A = pd.read_csv(I / "ages_dev.csv")
    E = pd.read_csv(I / "eligibility_dev.csv")
    G = pd.read_csv(I / "gate0_oof_alptdg.csv")
    A2 = A.merge(S[["scan_id", "patient_id"]], on="scan_id", how="left")
    for name, d in (("dev_scans.csv", S), ("labels_dev.csv", L), ("ages_dev.csv", A2), ("eligibility_dev.csv", E),
                    ("gate0_oof_alptdg.csv", G)):
        ok(f"{name}: no held-out patient", not (set(d.patient_id) & held), f"{len(set(d.patient_id) & held)} held-out")
        ok(f"{name}: development patients only", set(d.patient_id) <= set(fold_of),
           f"{d.patient_id.nunique()} patients, {len(d)} rows")
    ok("189 patients, 380 examinations", S.patient_id.nunique() == 189 and len(S) == 380,
       f"{S.patient_id.nunique()} / {len(S)}")
    ok("labels, ages, eligibility, Gate 0 rows", (len(L), len(A), len(E), len(G)) == (189, 380, 189, 189),
       f"{len(L)}, {len(A)}, {len(E)}, {len(G)}")
    ok("94 segmentation-eligible patients",
       int(E.seg_eligible.astype(str).str.lower().isin(["true", "1"]).sum()) == 94)
    ok("dev_scans.csv carries no label", not ({"idh", "codel", "idh_binary", "diagnosis"} & set(S.columns)),
       ", ".join(S.columns))
    ok("labels_dev.csv: split column = the patient's development fold of splits_v2.json",
       (L["split"].astype(str) == L.patient_id.map(lambda p: f"fold{fold_of.get(p, 'X')}")).all(),
       f"split values {sorted(set(L['split'].astype(str)))}")
    ok("labels: both IDH classes present, no missing IDH label", set(L.idh_binary) == {0, 1},
       f"{int((L.idh_binary == 1).sum())} IDH-mutant / {int((L.idh_binary == 0).sum())} IDH-wildtype")
    # ---- 4. image and mask checksums: development ALPTDG files only
    want = set(S[IMG].to_numpy().ravel())
    paths = [l.split(None, 1)[1].strip() for l in (I / "SHA256SUMS_dev_data").read_text().splitlines() if l.strip()]
    tops = sorted({p.split("/")[0] for p in paths})
    ok("SHA256SUMS_dev_data = the 1900 images and expert masks of dev_scans.csv", set(paths) == want and len(paths) == 1900,
       f"{len(paths)} files; top folders {tops}")
    ok("no PDGM / UCSD / held-out path", tops == ["UCSF-ALPTDG"] and not any(("PDGM" in p or "UCSD" in p) for p in paths))
    pat_dirs = {p.split("/")[1] for p in paths}
    ok("image folders = development ALPTDG identifiers of dev_scans.csv",
       pat_dirs == {p.split("/")[1] for p in want}, f"{len(pat_dirs)} ALPTDG identifier folders")
    nn = [l for l in (I / "nnunet_sha256.txt").read_text().splitlines() if l.strip()]
    ok("nnunet_sha256.txt: 5 checkpoint hashes, no patient data",
       len(nn) == 5 and all(l.split()[1] == f"fold_{k}/checkpoint_final.pth" for k, l in enumerate(nn)))
    extra = sorted(p.name for p in I.iterdir() if p.name not in FILES + ["AMENDMENT_ablation_frozen.md",
                                                                          "ablation_lock.json", "SHA256SUMS_inputs"])
    ok("no other file in the bundle", not extra, ", ".join(extra))
    # ---- report
    allok = all(r[1] for r in res)
    md = [f"# Ablation bundle check ({time.strftime('%F %T')})", "",
          f"Folder: {I}. Source: {SRC} (Gates 1-2 bundle), copied unchanged.", "",
          "| check | result | detail |", "|---|---|---|"]
    md += [f"| {n} | {'PASS' if o else 'FAIL'} | {d} |" for n, o, d in res]
    md += ["", f"**{'BUNDLE: DEVELOPMENT DATA ONLY, IDENTICAL TO GATES 1-2 (ALL PASS)' if allok else 'BUNDLE CHECK FAILED'}**", ""]
    (OUT / "BUNDLE_CHECK.md").write_text("\n".join(md))
    for n, o, d in res:
        print(("PASS " if o else "FAIL ") + n + (f"  ({d})" if d and len(d) < 160 else ""))
    print("ALL PASS" if allok else "BUNDLE CHECK FAILED")
    sys.exit(0 if allok else 1)


if __name__ == "__main__":
    main()
