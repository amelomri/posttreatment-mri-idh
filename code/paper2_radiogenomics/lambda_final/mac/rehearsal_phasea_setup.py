"""REHEARSAL, part 2a (Mac, development data only): builds a stand-in amel-filesystem tree so that the UNCHANGED
remote/run_final.sh (A0 gate, claim loop, gather, final copy, dry self-termination) runs on the Mac with two workers
(main + helper) sharing one claims folder. Nothing held-out or external is read (the id tokens of the real bundle are
used by the filesystem check only, as on Lambda).

Stand-ins (code path only; the A100 checks itself at A0 on Lambda):
  examinations   10 development UCSF-ALPTDG examinations: 6 as "alptdg_heldout" (3 patients, both visits), 3 as
                 "ucsd" (root ucsd -> FIN_UCSD), 1 as "pdgm_pair"; eligible sources M2:k, M1 and not eligible
  masks          FIN_FAKE_MASKS (the expert mask eroded by one voxel; no nnU-Net on the Mac)
  deep models    random-initialised checkpoints of the 5 architectures (FIN_HOME tree, same relative paths as
                 models_final.json; SHA-256 of the stand-ins recorded in the stand-in models_final.json); the stored
                 multi-task out-of-fold files are copied next to them (A0 step 5 reads them)
  nnU-Net files  placeholder files (A0 step 3 re-hashes them; never loaded)
  crop           G12_CROP=64 (CPU), G12_DEVICE=cpu
  A0             step 1 accepts "no GPU" and step 5 is informational in the rehearsal only; steps 2, 3, 4, 6 are real
  ~/venvs/gate12/bin/python -I rehearsal_phasea_setup.py --root ~/paper2_final_rehearsal/part2a"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd

H = Path.home()
REPO = H / "paper2_radiogenomics"
BUNDLE = H / "paper2_final_bundle/inputs"
AMEND_IN = H / "paper2_amend_bundle/inputs"
DATA = H / "paper2_gate0_bundle/data"
STAGE4 = H / "paper2_gate12_results/gate12_20261130_1451/run/masks"
MT = H / "paper2_gate12_results/MERGED/jobs"
IGN = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def copy_code(B):
    C = B / "code"
    shutil.copytree(REPO / "lambda_final", C / "kit", ignore=IGN)
    shutil.copytree(REPO / "lambda_amend", C / "amend_kit", ignore=IGN)
    shutil.copytree(REPO / "lambda_gate0", C / "gate0_kit", ignore=IGN)
    P = C / "paper2_radiogenomics"
    shutil.copytree(REPO / "src", P / "src", ignore=IGN)
    shutil.copytree(REPO / "configs", P / "configs", ignore=IGN)
    (P / "models/nnunet_v1").mkdir(parents=True)
    for n in ("plans.json", "dataset.json"):
        shutil.copy2(REPO / "models/nnunet_v1" / n, P / "models/nnunet_v1" / n)


def examinations():
    S = pd.read_csv(AMEND_IN / "dev_scans.csv")
    E = pd.read_csv(AMEND_IN / "eligibility_dev.csv")
    sys.path.insert(0, str(REPO / "lambda_amend"))
    from g12.inputs import mask_source
    E["src"] = E.folds_seen.map(mask_source)
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    A0P = set(pd.read_csv(BUNDLE / "a0_scans.csv").patient_id)
    S = S[~S.patient_id.isin(A0P) & S.visit.isin([1, 2])]
    two = S.groupby("patient_id").visit.nunique()
    S = S[S.patient_id.isin(two[two == 2].index)]
    pick, used = [], set()
    for want in ("M2:0", "M2:2", "M2:4"):                      # alptdg_heldout: 3 patients, both visits
        p = sorted(set(E[E.src == want].patient_id) & set(S.patient_id) - used)[0]
        used.add(p)
        pick += [(r, "alptdg_heldout", want) for r in S[S.patient_id == p].itertuples()]
    pick[0] = (pick[0][0], pick[0][1], "M1")                   # stand-in: one examination through the M1 ensemble
    pick[1] = (pick[1][0], pick[1][1], "")                     # and one not eligible (independent mask only)
    for want in ("M2:1", "M2:3", ""):                          # ucsd stand-ins: visit 1 of 3 more patients
        cand = set(S.patient_id) - used - set(E.patient_id) if want == "" else set(E[E.src == want].patient_id) & set(S.patient_id) - used
        p = sorted(cand)[0]
        used.add(p)
        r = next(S[(S.patient_id == p) & (S.visit == 1)].itertuples())
        pick.append((r, "ucsd", want))
    p = sorted(set(S.patient_id) - used)[0]                    # pdgm_pair stand-in (PDGM images are not on the Mac)
    r = next(S[(S.patient_id == p) & (S.visit == 1)].itertuples())
    pick.append((r, "pdgm_pair", ""))
    rows = []
    for i, (r, st, src) in enumerate(pick):
        rows.append(dict(scan_id=r.scan_id, patient_id=r.patient_id,
                         cohort={"ucsd": "UCSD-PTGBM", "pdgm_pair": "UCSF-PDGM"}.get(st, "UCSF-ALPTDG"), set=st,
                         visit=0 if st == "pdgm_pair" else int(r.visit), root="ucsd" if st == "ucsd" else "gate0",
                         t1n=r.t1n, t1c=r.t1c, t2w=r.t2w, t2f=r.t2f, expert_mask=r.expert_mask, label_map=r.label_map,
                         eligible_source=src, strict_clean=(i % 3 == 0) and st != "pdgm_pair"))
    return pd.DataFrame(rows)


def standin_models(I, home):
    import torch
    sys.path[:0] = [str(REPO / "lambda_final"), str(REPO / "lambda_amend"), str(REPO / "src")]
    os.environ.update(FIN_INPUTS=str(I), FIN_REHEARSAL="1", G12_REHEARSAL="1", G12_CROP="64")
    from fin.a2_infer import variant_config
    from radiogenomics.models import build_model
    from g12.dataset import model_folder
    M = json.loads((BUNDLE / "models_final.json").read_text())
    out = {}
    for v, d in M.items():
        torch.manual_seed(2026)
        m = build_model(variant_config(v), model_folder())
        f = home / "_standin" / f"{v}.pt"
        f.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"model": m.state_dict(), "rehearsal": "random initialisation (stand-in)"}, f)
        h = sha(f)
        out[v] = {}
        for key, x in d.items():
            dd = home / x["path"]
            dd.mkdir(parents=True, exist_ok=True)
            os.link(f, dd / "best.pt")
            if v == "multitask":
                shutil.copy2(MT / f"train__multitask__true__{key}/oof_predictions.csv", dd / "oof_predictions.csv")
            out[v][key] = dict(path=x["path"], sha256=h)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    R = Path(ap.parse_args().root).expanduser()
    if R.exists():
        sys.exit(f"{R} exists: remove it first (rehearsal folders only)")
    FS = R / "fs"
    B = FS / "paper2/final/L2"
    I = B / "inputs"
    copy_code(B)
    shutil.copytree(BUNDLE, I)
    shutil.copytree(AMEND_IN, FS / "paper2/amend/inputs")
    for d in (I, FS / "paper2/amend/inputs"):                  # the frozen bundles are read-only: writable copies
        for q in [d, *d.rglob("*")]:
            q.chmod(q.stat().st_mode | 0o200)
    (I / "final_lock.json").unlink(missing_ok=True)
    (FS / "paper2/gate0").mkdir(parents=True)
    os.symlink(DATA, FS / "paper2/gate0/data")
    os.symlink(DATA, FS / "paper2/final/ucsd_ptgbm")
    s4 = FS / "paper2/gate12/runs/gate12_20261130_1451"
    s4.mkdir(parents=True)
    os.symlink(STAGE4, s4 / "masks")
    nn = {}
    for k in range(5):
        f = FS / f"brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/fold_{k}/checkpoint_final.pth"
        f.parent.mkdir(parents=True)
        f.write_text(f"REHEARSAL placeholder, nnU-Net fold {k} (never loaded on the Mac)\n")
        nn[f"fold_{k}"] = sha(f)
    f = FS / "paper2/amend/nnunet_runs/nnunet_20261204_2303/model/fold_all/checkpoint_final.pth"
    f.parent.mkdir(parents=True)
    f.write_text("REHEARSAL placeholder, independent nnU-Net (never loaded on the Mac)\n")
    nn["independent"] = sha(f)
    (I / "nnunet_sha256.json").write_text(json.dumps(nn, indent=1))
    S = examinations()
    S.to_csv(I / "final_scans.csv", index=False)
    ages = pd.read_csv(AMEND_IN / "ages_dev.csv")
    A = S[["scan_id"]].merge(ages, on="scan_id", how="left")
    if A.age.isna().any():
        sys.exit("stand-in ages missing")
    A.to_csv(I / "ages_final.csv", index=False)
    home = R / "home"
    (I / "models_final.json").write_text(json.dumps(standin_models(I, home), indent=1))
    names = sorted(p.name for p in I.iterdir() if p.is_file() and p.name not in ("SHA256SUMS_inputs", "final_lock.json"))
    (I / "SHA256SUMS_inputs").write_text("".join(f"{sha(I / n)}  {n}\n" for n in names))
    env = dict(os.environ, FIN_INPUTS=str(I), FIN_KIT=str(B / "code/kit"), G12_KIT=str(B / "code/amend_kit"),
               G12_PROJECT=str(B / "code/paper2_radiogenomics"), FIN_G0_KIT=str(B / "code/gate0_kit"),
               PYTHONPATH=f"{B / 'code/kit'}:{B / 'code/amend_kit'}", FIN_REHEARSAL="1")
    add = H / "paper2_final_prelaunch/REHEARSAL_PLACEHOLDER_ADDENDUM.md"
    if not add.exists():
        add = R / "REHEARSAL_PLACEHOLDER_ADDENDUM.md"
        add.write_text("Rehearsal only: placeholder for the implementation addendum (not frozen).\n")
    r = subprocess.run([sys.executable, "-m", "fin.lock", "--write", "--addendum", str(add), "--out",
                        str(I / "final_lock.json")], cwd=str(B / "code/kit"), env=env, capture_output=True, text=True)
    print(r.stdout + r.stderr)
    if r.returncode:
        sys.exit("lock write failed")
    print(S[["scan_id", "patient_id", "set", "visit", "root", "eligible_source", "strict_clean"]].to_string(index=False))
    print(f"stand-in tree ready: {R}")


if __name__ == "__main__":
    main()
