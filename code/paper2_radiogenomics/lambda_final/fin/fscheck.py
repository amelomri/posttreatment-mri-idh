"""A0, item 3: amel-filesystem holds no held-out or external prediction or feature outside the known areas.

Walks ~/amel-filesystem/paper2 (FIN_FS_ROOT). A file is FLAGGED when its path, or (text files up to 200 MB; parquet
string columns) its content, contains an identifier of a held-out UCSF-ALPTDG / PDGM examination or patient, or of a
UCSD-PTGBM patient (inputs_final/id_tokens.json). Not walked: the raw images (gate0/data, final/ucsd_ptgbm), this
run's own code, inputs, shared and run folders. Known areas (listed, not failed): the Gate 0 runs, inputs and code
(gate0/runs, gate0/inputs, gate0/code: the protocol's Gate 0 extraction and its LOCKED tables) and the L1 run
(final/L1: file manifests). Every other flagged file passes only if its SHA-256 is in inputs_final/fs_allowed.json
(files recorded on the Mac before the freeze, e.g. the frozen split). Anything else: A0 fails.
  python -m fin.fscheck <out folder> <run id>"""
import json
import os
import re
import sys
from pathlib import Path

import pandas as pd

from .common import inputs, log, read_json, sha256, write_json

TEXT = {".csv", ".tsv", ".json", ".md", ".txt", ".log", ".yaml", ".yml", ".py", ".sh"}
SKIP = ["gate0/data", "final/ucsd_ptgbm"]
KNOWN = ["gate0/runs", "gate0/inputs", "gate0/code", "final/L1"]


def patterns():
    T = read_json(inputs() / "id_tokens.json")
    alts = [re.escape(t) for t in T["exact"]]
    rx = re.compile("|".join(alts)) if alts else None
    wb = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(t) for t in T["word"]) + r")(?![A-Za-z0-9])") \
        if T["word"] else None
    return rx, wb


def hit(s, rx, wb):
    m = (rx.search(s) if rx else None) or (wb.search(s) if wb else None)
    return m.group(0) if m else None


def run(out, run_id, root=None):
    root = Path(root or os.environ.get("FIN_FS_ROOT") or Path.home() / "amel-filesystem/paper2")
    allowed = set(read_json(inputs() / "fs_allowed.json")["sha256"])
    rx, wb = patterns()
    own = [f"final/L2/code", f"final/L2/inputs", f"final/L2/shared_{run_id}"] + \
        [f"final/L2/runs/{d.name}" for d in (root / "final/L2/runs").glob(f"{run_id}_*")]   # every worker of this run
    rows, n_files, known = [], 0, {}
    for dp, dns, fns in os.walk(root):
        rel = os.path.relpath(dp, root)
        rel = "" if rel == "." else rel
        if any(rel == p or rel.startswith(p + "/") for p in SKIP + own):
            dns[:] = []
            continue
        area = next((p for p in KNOWN if rel == p or rel.startswith(p + "/")), None)
        for fn in fns:
            n_files += 1
            f = Path(dp) / fn
            rp = f"{rel}/{fn}" if rel else fn
            if area:
                known[area] = known.get(area, 0) + 1
                continue
            why = None
            t = hit(rp, rx, wb)
            if t:
                why = f"path contains {t}"
            elif f.suffix in TEXT and f.stat().st_size <= 200 * 2 ** 20:
                try:
                    with open(f, "r", errors="ignore") as fh:
                        for line in fh:
                            t = hit(line, rx, wb)
                            if t:
                                why = f"content contains {t}"
                                break
                except OSError as e:
                    why = f"unreadable ({e})"
            elif f.suffix == ".parquet":
                try:
                    import pyarrow.parquet as pq
                    tb = pq.read_table(f)
                    for c in tb.column_names:
                        if str(tb.schema.field(c).type) in ("string", "large_string"):
                            for v in set(tb.column(c).to_pylist()):
                                t = hit(str(v), rx, wb)
                                if t:
                                    why = f"parquet column {c} contains {t}"
                                    break
                        if why:
                            break
                except Exception as e:
                    why = f"parquet unreadable ({type(e).__name__})"
            if why:
                h = sha256(f)
                rows.append(dict(path=rp, reason=why, sha256=h, status="allowed (recorded on the Mac)" if h in allowed
                                 else "NOT ALLOWED"))
    R = pd.DataFrame(rows, columns=["path", "reason", "sha256", "status"])
    R.to_csv(Path(out) / "a0_fs_check.csv", index=False)
    bad = R[R.status == "NOT ALLOWED"]
    res = dict(root=str(root), files_walked=n_files, known_areas=known, flagged=len(R), not_allowed=len(bad),
               passed=bool(len(bad) == 0))
    write_json(Path(out) / "a0_fs_check.json", res)
    log(f"filesystem check: {n_files} files, known areas {known}, flagged {len(R)}, NOT ALLOWED {len(bad)}")
    return res, bad


if __name__ == "__main__":
    r, b = run(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(r, indent=1))
    if len(b):
        print(b.to_string())
        sys.exit(1)
