"""On the instance (uploaded by copykit.py): sorts every entry of amel-filesystem into the copy tiers 1-4, by path only.
Only names and sizes are read (os.walk / lstat); no file is opened. Symbolic links are kept as links; the files a
link points to inside amel-filesystem are moved up to the link's tier (so data reached through links come with it).
Writes, in the work folder: tier<N>.all (every entry to copy, NUL-separated, relative to amel-filesystem),
tier<N>.reg (regular files only, to be hashed), tiers.json (counts and bytes).
Label tables (UCSF-PDGM-metadata*.csv, UCSD_PTGBM-clinical-information*.xlsx; IDH labels; copies already on the Mac)
are always reported by name in tiers.json (label_tables_found); with the 4th argument "skip-labels" they are left out
of the copy.
  python3 remote_tiers.py <amel-filesystem root> <manifest_81.tsv> <work folder> [skip-labels]"""
import bisect
import json
import os
import re
import sys
from pathlib import Path

ROOT = os.path.realpath(sys.argv[1])
MANIFEST = sys.argv[2]
W = Path(sys.argv[3])
SKIP_LABELS = len(sys.argv) > 4 and sys.argv[4] == "skip-labels"
LABEL_RE = re.compile(r"(^|/)(UCSF-PDGM-metadata[^/]*\.csv|UCSD_PTGBM-clinical-information[^/]*\.xlsx)$")

NN1 = "brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres/"
IND = "paper2/amend/nnunet_runs/nnunet_20261204_2303/model/"
T1_FILES = {ln.split("\t")[0] for ln in open(MANIFEST).read().splitlines()[1:] if ln.strip()}
T1_RE = [re.compile("^" + re.escape(NN1) + r"[^/]+\.json$"), re.compile("^" + re.escape(NN1) + r"fold_\d+/[^/]+\.json$"),
         re.compile("^" + re.escape(IND) + r"[^/]+\.json$"), re.compile("^" + re.escape(IND) + r"fold_all/[^/]+\.json$")]
T2_RE = [re.compile(r"(^|/)best\.pt$"),
         re.compile(r"^paper2/stage6w?/.*/M2_f\d+\.nii\.gz$"),
         re.compile(r"^paper2/final/L2/(code|inputs)/"),
         re.compile(r"^paper2/final/L1/"),
         re.compile(r"^paper2/amend/inputs(_superseded_\d+)?/"),
         re.compile(r"^paper2/[^/]+/(code|inputs)/"),
         re.compile(r"^paper2/.*lock[^/]*\.json$"),
         re.compile(r"\.(sif|simg)$")]
T3_RE = [re.compile(r"^paper2/final/ucsd_ptgbm/"),
         re.compile(r"^paper2/gate0/data/"),
         re.compile(r"^paper2/data/"),
         re.compile(r"^paper2/.*(^|/)(masks|masks_indep|nnUNet_preprocessed|nnUNet_raw|preprocessed)/"),
         re.compile(r"^paper2/amend/nnunet_data[^/]*/")]


def tier(rel):
    if rel in T1_FILES or any(r.search(rel) for r in T1_RE):
        return 1
    if any(r.search(rel) for r in T2_RE):
        return 2
    if any(r.search(rel) for r in T3_RE):
        return 3
    return 4


entries = {}          # rel -> [tier, kind ('f' file, 'l' link, 'o' other), size]
links = []            # (rel, tier, target rel inside ROOT)
venvs = []            # folders holding a pyvenv.cfg (tier 2 with their content)
for d, dirs, files in os.walk(ROOT, followlinks=False):
    rd = os.path.relpath(d, ROOT)
    rd = "" if rd == "." else rd + "/"
    if "pyvenv.cfg" in files:
        venvs.append(rd)
    for name in dirs + files:
        p = os.path.join(d, name)
        rel = rd + name
        st = os.lstat(p)
        if os.path.islink(p):
            t = tier(rel)
            entries[rel] = [t, "l", st.st_size]
            tgt = os.path.realpath(p)
            if tgt.startswith(ROOT + os.sep):
                links.append((rel, t, os.path.relpath(tgt, ROOT)))
        elif name in files:
            entries[rel] = [tier(rel), "f" if os.path.isfile(p) else "o", st.st_size]

keys = sorted(entries)


def under(prefix):
    """every entry at or under prefix"""
    i = bisect.bisect_left(keys, prefix)
    out = []
    while i < len(keys) and (keys[i] == prefix or keys[i].startswith(prefix + "/")):
        out.append(keys[i])
        i += 1
    return out


for v in venvs:
    for k in under(v.rstrip("/")):
        entries[k][0] = min(entries[k][0], 2)
changed = True
while changed:                                   # links into links: repeat until stable
    changed = False
    for rel, t, tgt in links:
        t = entries[rel][0]
        for k in under(tgt):
            if entries[k][0] > t:
                entries[k][0] = t
                changed = True

summary = {}
labels = [k for k in keys if LABEL_RE.search(k)]
summary["label_tables_found"] = [[k, entries[k][2]] for k in labels]
summary["label_tables_skipped"] = SKIP_LABELS
for n in (1, 2, 3, 4):
    sel = [k for k in keys if entries[k][0] == n and entries[k][1] in "fl" and not (SKIP_LABELS and k in labels)]
    reg = [k for k in sel if entries[k][1] == "f"]
    (W / f"tier{n}.all").write_bytes(b"".join(k.encode("utf-8", "surrogateescape") + b"\0" for k in sel))
    (W / f"tier{n}.reg").write_bytes(b"".join(k.encode("utf-8", "surrogateescape") + b"\0" for k in reg))
    summary[n] = {"entries": len(sel), "files": len(reg), "links": len(sel) - len(reg),
                  "bytes": sum(entries[k][2] for k in reg)}
missing81 = sorted(T1_FILES - {k for k in keys if entries[k][1] == "f"})
summary["missing_frozen_checkpoints"] = missing81
summary["other_entries_skipped"] = sum(1 for k in keys if entries[k][1] == "o")
(W / "tiers.json").write_text(json.dumps(summary, indent=1))
print(json.dumps({k: v for k, v in summary.items() if k not in ("missing_frozen_checkpoints", "label_tables_found")}))
print(f"label tables found (names only): {len(labels)}{' (left out of the copy)' if SKIP_LABELS else ''}")
print(f"frozen checkpoints missing on amel-filesystem: {len(missing81)}")
