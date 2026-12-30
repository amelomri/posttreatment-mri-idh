"""Part B step 1-2: record the hashes that the true-label Gate 0 must match (written by mac/4_prereg_freeze.sh after
PREREGISTRATION.md was filled and frozen). No git: the frozen, dated, read-only copy of PREREGISTRATION.md and its
SHA-256 take the place of a commit. Nothing is pushed anywhere.

  python -m g0.lock --frozen <frozen copy> --frozen-at "<date time>" --tables <dir> --split <dir>
                    [--code-snapshot <tar.gz>] [--prereg PREREGISTRATION.md] [--out lock.json]
Records: the frozen copy (path, SHA-256, date and time), the SHA-256 of PREREGISTRATION.md (must equal the frozen
copy), one SHA-256 over the Gate 0 code (kit g0/*.py, configs, the project's src/radiogenomics/*.py;
common.code_sha256) and of every file, the code snapshot archive, the SHA-256 of splits.json and of every *_dev table.
g0.gate0 --mode true (and --verify-lock) refuses to run if anything differs."""
import argparse
import json
import os
from pathlib import Path

from .common import PROJECT, RUN, code_files, code_sha256, now, sha256


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frozen", required=True)
    ap.add_argument("--frozen-at", required=True)
    ap.add_argument("--tables", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--code-snapshot", default=None)
    ap.add_argument("--prereg", default=os.environ.get("G0_PREREG", str(PROJECT / "PREREGISTRATION.md")))
    ap.add_argument("--out", default=os.environ.get("G0_LOCK", str(RUN / "gate0_lock.json")))
    a = ap.parse_args()
    tables = Path(a.tables)
    if sha256(a.frozen) != sha256(a.prereg):
        raise SystemExit("the frozen copy differs from PREREGISTRATION.md")
    L = dict(written=now(), frozen_copy=str(a.frozen), frozen_sha256=sha256(a.frozen), frozen_at=a.frozen_at,
             prereg=str(a.prereg), prereg_sha256=sha256(a.prereg), code_sha256=code_sha256(),
             code_snapshot=str(a.code_snapshot) if a.code_snapshot else None,
             code_snapshot_sha256=sha256(a.code_snapshot) if a.code_snapshot else None,
             split_folder=str(a.split), split_sha256=sha256(Path(a.split) / "splits.json"),
             tables={f.name: sha256(f) for f in sorted(tables.glob("*_dev.parquet"))},
             code_files={n: sha256(p) for n, p in code_files()})
    if not L["tables"]:
        raise SystemExit(f"no *_dev.parquet in {tables}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(L, indent=1))
    print(json.dumps({k: v for k, v in L.items() if k not in ("code_files", "tables")}, indent=1))
    print(f"lock written: {a.out}")


if __name__ == "__main__":
    main()
