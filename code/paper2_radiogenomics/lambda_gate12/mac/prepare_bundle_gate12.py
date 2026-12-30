"""Inputs of the Gate 1/2 run (Mac only; no Lambda). Writes ~/paper2_gate12_bundle/inputs/:
  dev_scans.csv, labels_dev.csv, ages_dev.csv, eligibility_dev.csv, gate0_oof_alptdg.csv, splits_v2.json,
  nnunet_sha256.txt, SHA256SUMS_dev_data
Development ALPTDG patients only (189 patients, 380 examinations: PID0795 has two ALPTDG identifiers); no held-out patient, no PDGM, no UCSD; dev_scans.csv
carries no label. The frozen pre-registration, the lock and SHA256SUMS_inputs are added by mac/freeze_gate12.sh.

  ~/venvs/gate12/bin/python prepare_bundle_gate12.py [--out ~/paper2_gate12_bundle/inputs]
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

import pandas as pd

H = Path.home()
RUN = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
FEAS = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/patients_appendix_b.csv"
DATA_SUMS = H / "paper2_gate0_bundle/SHA256SUMS_data"
NNUNET = H / "DGX_amel_mirror_20261019/brats_v2_full/nnunet_data/nnUNet_results/Dataset902_BraTS2024Post/" \
             "nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres"
MD5_P1 = H / "paper_cmig/run_kit/lambda_session/models_md5_mac.txt"
SPLIT_SHA = "70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2"


def sha(p, algo="sha256"):
    h = hashlib.new(algo)
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(H / "paper2_gate12_bundle/inputs"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sp_f = RUN / "split/v2/splits.json"
    assert sha(sp_f) == SPLIT_SHA, "split v2 SHA-256 differs"
    sp = json.loads(sp_f.read_text())
    fold_of = {p: k for k, f in enumerate(sp["folds"]) for p in f}
    held = set(sp["heldout"])
    shutil.copyfile(sp_f, out / "splits_v2.json")

    man = pd.read_csv(RUN / "split/v2/manifest.csv", dtype=str)
    m = man[(man.cohort == "UCSF-ALPTDG") & man.patient_id.isin(fold_of)].copy()
    m["fold"] = m.patient_id.map(fold_of)
    m["timepoint"] = m.timepoint.astype(float)
    # visits: visit 1 = the first examination of Gate 0 (pyradiomics_dev first_exam); visit 2 = the other examination
    # of the same ALPTDG identifier. PID0795 has two identifiers (PID0202, PID0203 -> PID1570): the second identifier's
    # examinations have no visit number (training only).
    fe = pd.read_parquet(RUN / "tables/pyradiomics_dev.parquet", columns=["scan_id", "first_exam"])
    m = m.merge(fe, on="scan_id", how="left")
    m["first_exam"] = m.first_exam.fillna(False).astype(bool)
    key1 = m[m.first_exam].set_index("patient_id").patient_key
    same = m.patient_key == m.patient_id.map(key1)
    m["visit"] = pd.NA
    m.loc[same & m.first_exam, "visit"] = 1
    m.loc[same & ~m.first_exam, "visit"] = 2
    S = m[["scan_id", "patient_id", "timepoint", "fold", "first_exam", "visit", "t1n", "t1c", "t2w", "t2f",
           "expert_mask", "label_map"]]
    L = pd.read_parquet(RUN / "tables/labels_dev.parquet")
    L = L[L.patient_id.isin(S.patient_id)][["patient_id", "split", "idh", "codel", "idh_provenance",
                                             "codel_provenance", "idh_binary"]]
    S = S[S.patient_id.isin(L[L.idh_binary >= 0].patient_id)].sort_values(["patient_id", "timepoint"])
    A = pd.read_parquet(RUN / "tables/age_dev.parquet")
    A = A[A.scan_id.isin(S.scan_id)][["scan_id", "age"]]
    E = pd.read_csv(FEAS)
    E = E[E.patient_id.isin(S.patient_id)][["patient_id", "folds_seen", "seg_eligible"]]
    G = pd.read_parquet(RUN / "gate0_TRUE/oof_UCSF-ALPTDG.parquet")
    # ---- checks
    for name, d in (("scans", S), ("labels", L), ("ages", A.merge(S[["scan_id", "patient_id"]])), ("eligibility", E),
                    ("gate0 oof", G)):
        assert not (set(d.patient_id) & held), f"{name}: held-out patient"
        assert set(d.patient_id) <= set(fold_of), f"{name}: not a development patient"
    assert S.patient_id.nunique() == 189 and len(S) == 380, (S.patient_id.nunique(), len(S))
    assert (S.visit == 1).sum() == 189 and (S.visit == 2).sum() == 189 and S.first_exam.sum() == 189
    assert len(L) == 189 and len(A) == 380 and len(E) == 189 and len(G) == 189
    assert set(G.patient_id) == set(S.patient_id)
    assert int(E.seg_eligible.sum()) == 94, int(E.seg_eligible.sum())
    assert not {"idh", "codel", "diagnosis", "idh_raw", "codel_raw"} & set(S.columns)
    S.to_csv(out / "dev_scans.csv", index=False)
    L.to_csv(out / "labels_dev.csv", index=False)
    A.to_csv(out / "ages_dev.csv", index=False)
    E.to_csv(out / "eligibility_dev.csv", index=False)
    G.to_csv(out / "gate0_oof_alptdg.csv", index=False)
    # ---- data checksums (from the Gate 0 bundle list; these files are on amel-filesystem since the Gate 0 run)
    want = set(S[["t1n", "t1c", "t2w", "t2f", "expert_mask"]].to_numpy().ravel())
    lines = []
    for line in DATA_SUMS.read_text().splitlines():
        h, p = line.split(None, 1)
        p = p.strip()
        if p.startswith("data/") and p[5:] in want:
            lines.append(f"{h}  {p[5:]}")
    assert len(lines) == len(want) == 380 * 5, (len(lines), len(want))
    (out / "SHA256SUMS_dev_data").write_text("\n".join(sorted(lines, key=lambda x: x.split()[1])) + "\n")
    # ---- nnU-Net checkpoints: SHA-256, cross-checked with Paper 1's MD5 list
    md5 = {l.split()[0]: l.split()[1] for l in MD5_P1.read_text().splitlines() if l.strip()}
    nl = []
    for k in range(5):
        p = NNUNET / f"fold_{k}/checkpoint_final.pth"
        key = f"nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_{k}/checkpoint_final.pth"
        assert sha(p, "md5") == md5[key], f"fold {k}: MD5 differs from Paper 1's list"
        nl.append(f"{sha(p)}  fold_{k}/checkpoint_final.pth")
    (out / "nnunet_sha256.txt").write_text("\n".join(nl) + "\n")
    print(f"inputs written to {out}: 189 development patients ({int((L.idh_binary == 1).sum())} IDH-mutant), "
          f"380 examinations (PID0795: two identifiers), 94 segmentation-eligible; {len(lines)} image / mask checksums; 5 nnU-Net checkpoints "
          f"(SHA-256; MD5 = Paper 1)")


if __name__ == "__main__":
    main()
