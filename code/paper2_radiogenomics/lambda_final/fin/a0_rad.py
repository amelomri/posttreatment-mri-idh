"""A0, item 6 (Gate 0 Python): radiomics environment of Phase A.
  - numpy, scipy, SimpleITK, PyRadiomics, nibabel versions = the Gate 0 Lambda record (inputs_final/gate0_versions.json)
  - the expert-mask features of 1 development examination, extracted with fin.a3_radiomics.extract (Gate 0 code, the
    manifest row of that examination), equal the Gate 0 development table (inputs_final/a0_radiomics_ref.csv):
    relative difference <= 1e-9 (|a - b| <= 1e-9 * max(1, |b|); 1 ulp of a 1e10 feature is 2e-6)
  python -m fin.a0_rad <out folder>"""
import importlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .common import cfg, env_path, inputs, read_json


def main():
    out = Path(sys.argv[1])
    want = read_json(inputs() / "gate0_versions.json")
    got = {}
    for m in want:
        x = importlib.import_module({"pyradiomics": "radiomics", "SimpleITK": "SimpleITK"}.get(m, m))
        got[m] = getattr(x, "__version__", "?")
    diff = {m: (want[m], got[m]) for m in want if str(got[m]) != str(want[m])}
    if diff:
        print(f"FAIL: package versions differ from Gate 0: {diff}")
        sys.exit(1)
    from .a3_radiomics import extract
    R = pd.read_csv(inputs() / "a0_radiomics_ref.csv")
    row = read_json(inputs() / "a0_radiomics_row.json")
    data = env_path("FIN_DATA")
    for k in ("t1n", "t1c", "t2w", "t2f", "expert_mask"):
        row[k] = str(data / row[k])
    row["brain_mask"] = None
    F, V, N = extract([row], str(inputs() / "pyradiomics_params.yaml"), jobs=1)
    F.to_csv(out / "a0_radiomics_features.csv", index=False)
    cols = [c for c in R.columns if c != "scan_id"]
    a = F.reindex(columns=cols).to_numpy(float)[0]
    b = R[cols].to_numpy(float)[0]
    both_nan = np.isnan(a) & np.isnan(b)
    r = np.where(both_nan, 0.0, np.abs(a - b) / np.maximum(1.0, np.abs(b)))    # relative (features up to ~1e10)
    d = float(np.nanmax(np.where(np.isnan(r), np.inf, r)))
    da = float(np.nanmax(np.where(both_nan, 0.0, np.abs(a - b))))
    tol = cfg()["a0"]["radiomics_tolerance_relative"]
    msg = (f"versions {got}; {len(cols)} features of {row['scan_id']}: max relative difference vs Gate 0 = {d:.3g} "
           f"(<= {tol}; max absolute {da:.3g})")
    if not d <= tol:
        print("FAIL: " + msg)
        sys.exit(1)
    print("PASS: " + msg)


if __name__ == "__main__":
    main()
