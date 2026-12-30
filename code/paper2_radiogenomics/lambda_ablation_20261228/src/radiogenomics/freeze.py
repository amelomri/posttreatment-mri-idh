"""Save once, with checksums (PREREGISTRATION.md "What is saved"). Run after each stage; files already listed are
checked, new files are added. Everything lives in work/ on the persistent filesystem.

  work/provenance/CHECKSUMS.sha256   SHA-256 of: manifest, links (sheet + suspected), patients, splits.json,
                                     brats_matches / brats_overlap (provenance), audit tables, feature tables and their
                                     .json (PyRadiomics configuration and version), all prediction files, run folders
                                     (config.json, log.csv, val_*.csv, best.pt), results tables; with --masks also the
                                     nnU-Net outputs (masks/<scan>/M1_ens, M2_f*, probs.npz; about 1 h on the network
                                     filesystem for all scans)
  work/provenance/env_<time>.txt     Python and package versions (pip freeze), GPU, nnU-Net, PyRadiomics
  work/provenance/code_<hash>.tar.gz src/, configs/, scripts/, PREREGISTRATION.md at this code version (io_utils.code_hash)

Run:  python -m radiogenomics.freeze [--masks]        add / check
      python -m radiogenomics.freeze --verify         only check: changed or missing files are listed (exit 1)
A file whose checksum changes is reported and NOT overwritten in the list: decide whether the change was intended.
"""
import argparse
import datetime
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

from .io_utils import ROOT, code_hash, paths, sha256

PATTERNS = ["manifest.csv", "manifest_skipped.csv", "patient_links.csv", "suspected_links.csv", "patients.csv",
            "splits.json", "brats_matches.csv", "brats_overlap.csv", "heldout_access.log", "audit/*.csv",
            "audit/*.txt", "audit/*.md", "features/*.csv", "features/*.json", "predictions/**/*.csv", "runs/*/*/*/config.json",
            "runs/*/*/*/log.csv", "runs/*/*/*/val_predictions.csv", "runs/*/*/*/val_all_epochs.csv",
            "runs/*/*/*/best.pt", "tables/*.csv", "tables/*.md", "cache/preprocess_log.csv", "masks/masks_failed.csv"]
GROWING = {"heldout_access.log", "val_all_epochs.csv", "log.csv"}   # appended while runs go on: re-listed, not flagged
REPORTS = ("tables/", "audit/")                                      # reports, rebuilt by each gate: re-listed


def relist(rel):
    return Path(rel).name in GROWING or rel.startswith(REPORTS)
MASKS = ["masks/*/M1_ens.nii.gz", "masks/*/M2_f*.nii.gz", "masks/*/probs.npz"]


def files(work, masks):
    out = set()
    for p in PATTERNS + (MASKS if masks else []):
        out |= {f for f in work.glob(p) if f.is_file() and "smoke" not in f.parts}
    return sorted(out)


def env_text():
    lines = [f"date {datetime.datetime.now().isoformat(timespec='seconds')}", f"python {sys.version}",
             f"platform {platform.platform()}", f"code_hash {code_hash()}"]
    for cmd in ([sys.executable, "-m", "pip", "freeze"],
                ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"]):
        try:
            lines += [f"$ {' '.join(cmd[-3:])}", subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout]
        except Exception as e:
            lines.append(f"$ {cmd[0]}: {e}")
    try:
        import torch
        lines.append(f"torch {torch.__version__} cuda {torch.version.cuda} cudnn {torch.backends.cudnn.version()}")
    except Exception:
        pass
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--masks", action="store_true", help="also the nnU-Net outputs (slow on the network filesystem)")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    work = Path(paths()["work"]["manifest"]).parent
    prov = work / "provenance"
    prov.mkdir(parents=True, exist_ok=True)
    lst = prov / "CHECKSUMS.sha256"
    known = {}
    if lst.exists():
        for line in lst.read_text().splitlines():
            h, _, rel = line.partition("  ")
            known[rel] = h
    changed, missing, added = [], [], 0
    for rel, h in known.items():
        f = work / rel
        if not f.exists():
            missing.append(rel)
        elif not relist(rel) and (a.masks or not rel.startswith("masks/") or rel.endswith(".csv")) \
                and sha256(f) != h:
            changed.append(rel)
    if a.verify:
        print(f"{len(known)} files listed; changed: {len(changed)}; missing: {len(missing)}")
        for r in changed[:50]:
            print("  CHANGED", r)
        for r in missing[:50]:
            print("  MISSING", r)
        sys.exit(1 if changed or missing else 0)
    for f in files(work, a.masks):
        rel = str(f.relative_to(work))
        if rel not in known or relist(rel):
            known[rel] = sha256(f)
            added += 1
    lst.write_text("".join(f"{h}  {r}\n" for r, h in sorted(known.items())))
    ch = code_hash()
    tar = prov / f"code_{ch}.tar.gz"
    if not tar.exists():
        with tarfile.open(tar, "w:gz") as t:
            for sub in ("src", "configs", "scripts", "PREREGISTRATION.md"):
                t.add(ROOT / sub, arcname=sub, filter=lambda x: None if "__pycache__" in x.name else x)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    (prov / f"env_{stamp}.txt").write_text(env_text())
    print(f"{lst}: {len(known)} files ({added} added or re-listed); changed since listed: {len(changed)}; "
          f"missing: {len(missing)}; code {tar.name}; environment env_{stamp}.txt")
    for r in changed[:50]:
        print("  CHANGED (list keeps the old checksum; check why):", r)
    for r in missing[:50]:
        print("  MISSING:", r)


if __name__ == "__main__":
    main()
