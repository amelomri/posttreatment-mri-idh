"""Lock of the Gates 1-2 pre-registration (no git): the frozen dated copy of PREREGISTRATION.md, the SHA-256 of the
exact code that runs (g12.common.code_sha256), of the frozen split and of every input table.

  python -m g12.lock --write --prereg <frozen copy> --out <inputs>/gate12_lock.json   (Mac, mac/freeze_gate12.sh)
  python -m g12.lock --verify                                                         (Lambda phase 0, every true-label job)

Training on true labels refuses to start unless every hash matches (FatalError)."""
import argparse
from pathlib import Path

from .common import FatalError, cfg, code_sha256, inputs_dir, now, read_json, sha256, write_json

INPUT_FILES = ["dev_scans.csv", "labels_dev.csv", "ages_dev.csv", "eligibility_dev.csv", "gate0_oof_alptdg.csv",
               "splits_v2.json"]


def current(prereg):
    I = inputs_dir()
    return dict(prereg_sha256=sha256(prereg), code_sha256=code_sha256(),
                split_sha256=sha256(I / "splits_v2.json"),
                inputs={f: sha256(I / f) for f in INPUT_FILES})


def write(prereg, out, frozen_at):
    d = current(prereg)
    if d["split_sha256"] != cfg()["split_sha256"]:
        raise FatalError("split differs from the frozen split v2")
    d.update(prereg_frozen_copy=Path(prereg).name, prereg_frozen_at=frozen_at, lock_written=now())
    write_json(out, d)
    return d


def verify(require=True):
    I = inputs_dir()
    lk, pre = I / "gate12_lock.json", I / "PREREGISTRATION_gate12_frozen.md"
    if not lk.exists() or not pre.exists():
        if require:
            raise FatalError(f"no lock or frozen pre-registration in {I}: true-label training refused")
        return None
    L = read_json(lk)
    C = current(pre)
    bad = [k for k in ("prereg_sha256", "code_sha256", "split_sha256") if L[k] != C[k]]
    bad += [f"input {f}" for f in INPUT_FILES if L["inputs"].get(f) != C["inputs"][f]]
    if bad:
        raise FatalError(f"lock mismatch ({', '.join(bad)}): true-label training refused")
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--prereg")
    ap.add_argument("--out")
    ap.add_argument("--frozen-at", default=None)
    a = ap.parse_args()
    if a.write:
        d = write(a.prereg, a.out, a.frozen_at or now())
        print(f"lock written: {a.out}\n  code {d['code_sha256']}\n  prereg {d['prereg_sha256']}\n  split {d['split_sha256']}")
    if a.verify:
        L = verify(require=True)
        print(f"lock OK: frozen {L['prereg_frozen_at']}, code {L['code_sha256'][:16]}..., prereg {L['prereg_sha256'][:16]}...")


if __name__ == "__main__":
    main()
