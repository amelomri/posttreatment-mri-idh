"""Mac only, after L1R (file names, SHA-256 values and the L1R record only; no image, mask or label is opened).

  paths <L1R run folder (Mac copy)> <out csv>
        checks the L1R result (REORIENT_SUMMARY.json PASS; REORIENT_RECORD.tsv = its SHA-256; 890 rows = the kit's
        reorient_list.tsv, all verified; sources = L1 SHA-256 before and after; copies LPS) and writes the UCSD paths
        file for prepare_final_bundle.py --ucsd-paths: scan_id,t1n,t1c,t2w,t2f,expert_mask,label_map, paths relative to
        the UCSD data root (lps/<scan_id>/<file>); label map 1:1,2:2,3:3,4:4 (BraTS 2024 labels, as UCSF-ALPTDG).
  add   <L1R run folder (Mac copy)> <inputs folder> <addendum note>
        after prepare_final_bundle.py and before fin.lock --write: adds the re-orientation record, its report and the
        dated addendum note to the label-free inputs and lists them in SHA256SUMS_inputs (the lines already there are
        kept unchanged), so that the final lock covers them.
  ~/venvs/gate0/bin/python -I finish_L1R.py paths|add ...
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pandas as pd

KIT = Path(__file__).resolve().parent.parent
ORDER = ["t1n", "t1c", "t2w", "t2f", "expert_mask"]
LABEL_MAP = "1:1,2:2,3:3,4:4"
ADDED = {"REORIENT_RECORD.tsv": "ucsd_reorient_record.tsv", "REORIENT_REPORT.md": "ucsd_reorient_report.md"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check(run):
    run = Path(run)
    if not (run / "DONE").exists():
        sys.exit(f"L1R did not finish: {run}")
    S = json.loads((run / "REORIENT_SUMMARY.json").read_text())
    if S["result"] != "PASS" or sha(run / "REORIENT_RECORD.tsv") != S["record_sha256"]:
        sys.exit("L1R summary not PASS, or the record differs from its SHA-256")
    if any(a != b for a, b in S["checks"].values()):
        sys.exit("L1R checks not all as expected")
    L = pd.read_csv(KIT / "lists/reorient_list.tsv", sep="\t", dtype=str)
    R = pd.read_csv(run / "REORIENT_RECORD.tsv", sep="\t", dtype=str)
    m = L.merge(R, on=["scan_id", "kind"], how="outer", suffixes=("", "_r"), indicator=True)
    T = lambda c: m[c].astype(str).str.lower().eq("true")
    ok = ((m._merge == "both") & (m.source == m.source_r) & (m["copy"] == m.copy_r) & (m.l1_sha256 == m.l1_sha256_r)
          & (m.source_sha256 == m.l1_sha256) & (m.source_sha256_end == m.l1_sha256) & (m.copy_axcodes == "LPS")
          & T("ok") & T("positions_identical") & T("values_identical") & (m.copy_sha256 == m.copy_sha256_end)
          & m["copy"].str.match(r"^lps/UCSD-PTGBM-\d{4}_\d{2}/"))
    if len(m) != 890 or not ok.all():
        sys.exit(f"record does not match the kit's list: {int((~ok).sum())} of {len(m)} rows not as required")
    return R, S


def paths(run, out):
    R, S = check(run)
    P = R.pivot(index="scan_id", columns="kind", values="copy")[ORDER].reset_index()
    P["label_map"] = LABEL_MAP
    if len(P) != 178 or P[ORDER].isna().any().any():
        sys.exit("paths: expected 178 examinations with 5 files each")
    P.to_csv(out, index=False)
    print(f"UCSD paths written: {out} ({len(P)} examinations; SHA-256 {sha(out)}); L1R record {S['record_sha256']}")


def add(run, inputs, note):
    run, I, note = Path(run), Path(inputs), Path(note)
    check(run)
    if (I / "final_lock.json").exists():
        sys.exit("final_lock.json already exists: the record must be added before the lock is written")
    old = (I / "SHA256SUMS_inputs").read_text().splitlines()
    names = {ln.split(None, 1)[1].strip() for ln in old}
    bad = [ln.split(None, 1)[1] for ln in old if sha(I / ln.split(None, 1)[1].strip()) != ln.split()[0]]
    if bad:
        sys.exit(f"inputs differ from SHA256SUMS_inputs before the addition: {bad[:5]}")
    pairs = [(run / a, b) for a, b in ADDED.items()] + [(note, note.name)]
    for src, name in pairs:
        if name in names or (I / name).exists():
            sys.exit(f"{name} already in the inputs")
        shutil.copy2(src, I / name)
        if sha(I / name) != sha(src):
            sys.exit(f"copy of {name} differs")
    files = sorted(f.name for f in I.iterdir() if f.name != "SHA256SUMS_inputs")
    if set(files) != names | {n for _, n in pairs}:
        sys.exit("unexpected files in the inputs folder")
    (I / "SHA256SUMS_inputs").chmod(0o644)
    (I / "SHA256SUMS_inputs").write_text("".join(f"{sha(I / f)}  {f}\n" for f in files))
    new = (I / "SHA256SUMS_inputs").read_text().splitlines()
    if not set(old) <= set(new) or len(new) != len(old) + len(pairs):
        sys.exit("SHA256SUMS_inputs: earlier lines changed")
    for f in I.iterdir():
        f.chmod(0o444)
    for src, name in pairs:
        print(f"added to the inputs: {name}  {sha(I / name)}")
    print(f"SHA256SUMS_inputs {sha(I / 'SHA256SUMS_inputs')} ({len(new)} files)")


if __name__ == "__main__":
    cmd, *a = sys.argv[1:]
    {"paths": paths, "add": add}[cmd](*a)
