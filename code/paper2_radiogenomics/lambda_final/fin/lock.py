"""Lock of the final evaluation code (no git): SHA-256 of this kit's code (fin.common.code_sha256), of every file of
inputs_final (SHA256SUMS_inputs), of the Gate 0 kit copy (gate0_kit_sha256.json) and of the frozen hashes file.
  python -m fin.lock --write --addendum <frozen implementation addendum> --out <inputs_final>/final_lock.json   (Mac)
  python -m fin.lock --verify                                                                              (A0)"""
import argparse
import os
from pathlib import Path

from .common import KIT, FatalError, code_sha256, inputs, now, read_json, sha256, write_json


def gate0_kit_sha():
    """SHA-256 over the Gate 0 kit copy (g0/*.py, configs/*.yaml), relative names"""
    import hashlib
    root = Path(os.environ.get("FIN_G0_KIT") or KIT.parent / "lambda_gate0")
    h = hashlib.sha256()
    for sub, pat in (("g0", "*.py"), ("configs", "*.yaml")):
        for p in sorted((root / sub).glob(pat)):
            h.update(f"{sub}/{p.name}".encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def inputs_sums():
    I = inputs()
    out = {}
    for line in (I / "SHA256SUMS_inputs").read_text().splitlines():
        h, f = line.split(None, 1)
        out[f.strip().lstrip("*").lstrip("./")] = h
    return out


def current():
    I = inputs()
    sums = inputs_sums()
    bad = [f for f, h in sums.items() if sha256(I / f) != h]
    if bad:
        raise FatalError(f"inputs_final differ from SHA256SUMS_inputs: {bad[:5]}")
    return dict(code_sha256=code_sha256(), gate0_kit_sha256=gate0_kit_sha(),
                inputs_sums_sha256=sha256(I / "SHA256SUMS_inputs"))


def write(addendum, out):
    d = current()
    d.update(addendum=Path(addendum).name, addendum_sha256=sha256(addendum), lock_written=now())
    write_json(out, d)
    return d


def verify():
    L = read_json(inputs() / "final_lock.json")
    C = current()
    bad = [k for k in ("code_sha256", "gate0_kit_sha256", "inputs_sums_sha256") if L[k] != C[k]]
    if bad:
        raise FatalError(f"final lock mismatch ({', '.join(bad)})")
    return L


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--addendum")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.write:
        d = write(a.addendum, a.out)
        print(f"final lock written: {a.out}\n  code {d['code_sha256']}\n  gate0 kit {d['gate0_kit_sha256']}\n"
              f"  inputs {d['inputs_sums_sha256']}\n  addendum {d['addendum_sha256']}")
    if a.verify:
        L = verify()
        print(f"final lock OK: code {L['code_sha256'][:16]}…, written {L['lock_written']}")


if __name__ == "__main__":
    main()
