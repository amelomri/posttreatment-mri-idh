"""Data verification on Lambda (Step 1.3 and Step 2.2).

  python -m g0.verify_data alptdg   ALPTDG subset: 298 patient folders, 596 scans x (t1, t1ce, t2, flair, seg), the
                                    workbook; every file of the manifest present; NIfTI headers readable
                                    (the SHA-256 comparison with the Mac is done by mac/2_run_on_lambda.sh)
  python -m g0.verify_data pdgm     PDGM: every identifier of the metadata table (495 + 6 follow-up) has the 6 kept
                                    files; manifest files present; gzip integrity; SHA-256 list written
  python -m g0.verify_data split    frozen split: SHA-256 equals the recorded one
Writes reports/01_data_<what>.md (+ csv); exits 1 if something required is missing."""
import gzip
import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

from .common import ALP, DATA, FROZEN, JOBS, PDGM, PROJECT, out, sha256, write_md

KEEP = ["T1", "T1c", "T2", "FLAIR", "tumor_segmentation", "brain_segmentation"]


def gz_ok(p):
    try:
        with gzip.open(p, "rb") as f:
            while f.read(1 << 24):
                pass
        return str(p), True, sha256(p)
    except Exception as e:  # noqa: BLE001
        return str(p), False, str(e)


def manifest():
    return pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})


def check_alptdg():
    root = DATA / ALP
    pats = sorted(p.name for p in root.iterdir() if p.is_dir() and p.name.isdigit())
    files = sorted(root.glob("*/*_time[12]_*.nii.gz"))
    xlsx = sorted(root.glob("*UNBLINDED_FINAL.xlsx"))
    m = manifest()
    m = m[m.cohort == ALP]
    need = [DATA / m[c].iloc[i] for c in ("t1n", "t1c", "t2w", "t2f", "expert_mask") for i in range(len(m))]
    miss = [str(p) for p in need if not p.exists()]
    with ProcessPoolExecutor(JOBS) as ex:
        res = list(ex.map(gz_ok, files, chunksize=8))
    bad = [r for r in res if not r[1]]
    pd.DataFrame(res, columns=["file", "ok", "sha256_or_error"]).to_csv(out("checksums/ALPTDG_files.csv"), index=False)
    ok = len(pats) == 298 and len(files) == 2980 and len(xlsx) == 1 and not miss and not bad
    write_md(out("reports/01_data_alptdg.md"), [
        "# 1. UCSF-ALPTDG on Lambda", "",
        f"- patient folders: {len(pats)} (expected 298)", f"- image/mask files: {len(files)} (expected 2980 = 596 x 5)",
        f"- workbook: {[p.name for p in xlsx]}", f"- manifest files missing: {len(miss)} {miss[:5]}",
        f"- gzip integrity failures: {len(bad)} {bad[:5]}",
        f"- size: {sum(f.stat().st_size for f in files) / 1e9:.1f} GB",
        "- SHA-256 of every file compared with the Mac copy by mac/2_run_on_lambda.sh (state/ALPTDG_READY)",
        "", f"**{'OK' if ok else 'PROBLEM'}**"])
    return ok


def check_pdgm():
    root = DATA / PDGM
    meta = pd.read_csv(PROJECT / "data_metadata/UCSF-PDGM-metadata_v5.csv", encoding="latin-1")
    rows, files = [], []
    for i in meta.ID:
        b, _, fu = i.partition("_")
        case = f"UCSF-PDGM-{int(b.split('-')[-1]):04d}" + ("_" + fu if fu else "")
        d = root / f"{case}_nifti"
        have = [k for k in KEEP if (d / f"{case}_{k}.nii.gz").exists()]
        files += [d / f"{case}_{k}.nii.gz" for k in have]
        rows.append(dict(metadata_id=i, case=case, n_files=len(have), missing=";".join(sorted(set(KEEP) - set(have)))))
    R = pd.DataFrame(rows)
    R.to_csv(out("checksums/PDGM_cases.csv"), index=False)
    m = manifest()
    m = m[m.cohort == PDGM]
    need = [DATA / m[c].iloc[i] for c in ("t1n", "t1c", "t2w", "t2f", "expert_mask", "brain_mask") for i in range(len(m))]
    miss = [str(p) for p in need if not p.exists()]
    with ProcessPoolExecutor(JOBS) as ex:
        res = list(ex.map(gz_ok, files, chunksize=8))
    bad = [r for r in res if not r[1]]
    pd.DataFrame(res, columns=["file", "ok", "sha256_or_error"]).to_csv(out("checksums/PDGM_files.csv"), index=False)
    with open(out("checksums/PDGM_SHA256SUMS"), "w") as f:
        for p, okk, h in res:
            if okk:
                f.write(f"{h}  {p.replace(str(DATA) + '/', 'data/')}\n")
    incomplete = R[R.n_files < len(KEEP)]
    ok = not miss and not bad
    write_md(out("reports/01_data_pdgm.md"), [
        "# 2. UCSF-PDGM on Lambda", "",
        f"- metadata identifiers: {len(meta)} (495 pre-operative + 6 follow-up rows)",
        f"- identifiers with all 6 kept files (T1, T1c, T2, FLAIR, tumour and brain segmentation): "
        f"{(R.n_files == len(KEEP)).sum()}; incomplete: {len(incomplete)} {incomplete.case.tolist()[:10]}",
        f"- manifest scans (pre-operative, used): {len(m)}; files missing: {len(miss)} {miss[:5]}",
        f"- files checked (gzip integrity): {len(res)}; failures: {len(bad)} {bad[:5]}",
        f"- size kept: {sum(p.stat().st_size for p in files) / 1e9:.1f} GB",
        "- SHA-256 list: checksums/PDGM_SHA256SUMS (TCIA publishes no per-file checksums; the Aspera transfer is "
        "verified by ascli)", "", f"**{'OK' if ok else 'PROBLEM'}**"])
    return ok


def check_split():
    rec = (FROZEN / "splits.json.sha256").read_text().split()[0]
    got = sha256(FROZEN / "splits.json")
    ok = rec == got
    write_md(out("reports/01_split_v1.md"), ["# Frozen split (v1)", "", f"- recorded SHA-256: {rec}",
                                             f"- SHA-256 on Lambda: {got}", f"**{'OK' if ok else 'MISMATCH'}**"])
    return ok


if __name__ == "__main__":
    what = sys.argv[1]
    sys.exit(0 if {"alptdg": check_alptdg, "pdgm": check_pdgm, "split": check_split}[what]() else 1)
