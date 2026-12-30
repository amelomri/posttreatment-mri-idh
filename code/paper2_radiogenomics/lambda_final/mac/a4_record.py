"""A4 (Mac, blind, after the final copy of L2): every returned output is checked and hashed, the maximum repeat
difference is recorded (implementation addendum section 3) and the mask QC failure list (addendum item 1) is written,
BEFORE any label is read. Appends one entry to DECISIONS_LOG.md (backup first).
Phase B refuses to start unless this entry exists and matches the PHASE_A folder.
  ~/venvs/gate0/bin/python -I a4_record.py --run <run id>
Reads only label-free files: PHASE_A tables, job and run folders (checksums), A0 results."""
import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import pandas as pd
import yaml

H = Path.home()
KIT = Path(__file__).resolve().parent.parent                      # the kit: configs/final.yaml (stop limit 0.01)
RESULTS = H / "paper2_final_results/L2"
LOG = H / "paper2_radiogenomics/DECISIONS_LOG.md"
BACKUP = H / "paper2_final_prelaunch"
LABEL_WORDS = ("idh", "codel", "1p19q", "mgmt", "diagnosis", "grade", "subtype", "survival", "os_days", "dead")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sums_ok(d):
    bad = []
    for ln in (d / "SHA256SUMS").read_text().splitlines():
        h, f = ln.split(None, 1)
        f = f.strip()
        if not (d / f).exists() or sha(d / f) != h:
            bad.append(f)
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--results", default=str(RESULTS))
    ap.add_argument("--log", default=str(LOG))
    ap.add_argument("--dry", action="store_true", help="checks and record file only; DECISIONS_LOG.md untouched")
    ap.add_argument("--inputs", default=str(H / "paper2_final_bundle/inputs"), help="the frozen label-free bundle")
    a = ap.parse_args()
    D = Path(a.results) / a.run
    P = D / "shared/PHASE_A"
    log = Path(a.log)
    stop = lambda m: sys.exit(f"A4 STOPPED: {m}")  # noqa: E731
    if not (P / "DONE").exists():
        stop(f"{P}/DONE missing (Phase A not finished or not copied)")
    if f"A4 record of run {a.run}" in log.read_text():
        stop(f"DECISIONS_LOG.md already holds the A4 record of run {a.run}")
    bad = sums_ok(P)
    if bad:
        stop(f"PHASE_A files differ from SHA256SUMS: {bad[:5]}")
    nj, badj = 0, []
    for d in sorted((D / "shared/jobs").iterdir()):
        if d.is_dir() and not d.name.startswith((".", "_stale_")):
            nj += 1
            if not (d / "DONE").exists() or sums_ok(d):
                badj.append(d.name)
    if badj:
        stop(f"job folders not verified: {badj[:5]}")
    runs = {}
    for r in sorted((D / "runs").glob(f"{a.run}_*")):
        b = sums_ok(r) if (r / "SHA256SUMS").exists() else ["no SHA256SUMS"]
        a0 = json.loads((r / "A0/a0_result.json").read_text())["passed"] if (r / "A0/a0_result.json").exists() else None
        runs[r.name] = dict(sums_ok=not b, a0_passed=a0, run_done=(r / "RUN_DONE").read_text().strip()
                            if (r / "RUN_DONE").exists() else "missing")
    if not runs.get(f"{a.run}_main", {}).get("a0_passed"):      # a helper whose A0 failed stopped before any claim
        stop(f"A0 of the main instance not passed: {runs}")
    cols = [f"{f.name}:{c}" for f in sorted(P.glob("*.csv")) for c in pd.read_csv(f, nrows=0).columns
            if any(w in c.lower() for w in LABEL_WORDS)]
    if cols:
        stop(f"label-like columns in PHASE_A: {cols[:5]}")
    # completeness (label-free): every examination of the frozen scan list, its expert condition, 15 fold models
    S = pd.read_csv(Path(a.inputs) / "final_scans.csv")
    C0 = pd.read_csv(P / "conditions.csv")
    miss = sorted(set(S.scan_id) - set(C0[C0.condition == "expert"].base_scan))
    extra = sorted(set(C0.base_scan) - set(S.scan_id))
    if miss or extra:
        stop(f"examinations missing from PHASE_A {miss[:5]} or not in the scan list {extra[:5]}")
    Dp = pd.read_csv(P / "deep_predictions.csv", usecols=["scan_id", "variant", "fold", "seed"])
    n = Dp.groupby(["variant", "scan_id"]).size()
    want = C0.scan_id.nunique() * 4 + int(((C0.set == "alptdg_heldout") & (C0.condition == "expert") &
                                           (C0.visit == 1)).sum())
    if (n != 15).any() or len(n) != want:
        stop(f"deep predictions incomplete: {int((n != 15).sum())} model x condition cells without 15 fold models; "
             f"{len(n)} cells (expected {want})")
    # repeatability check (amendment B; implementation addendum section 3): every fold model re-scored min(12, its
    # conditions) in reverse order; the stop limit (0.01) is unchanged; the maximum observed difference is recorded here
    fc = yaml.safe_load((KIT / "configs/final.yaml").read_text())
    tol, per = float(fc["floor_tolerance"]), int(fc["floor_rows_per_model"])
    if not (P / "deep_floor.csv").exists():
        stop("PHASE_A/deep_floor.csv missing (repeatability check)")
    Fl = pd.read_csv(P / "deep_floor.csv")
    if not len(Fl) or Fl.abs_diff.isna().any():
        stop("deep_floor.csv empty or with missing differences")
    key = ["variant", "fold", "seed"]
    nf, nd = Fl.groupby(key).size(), Dp.groupby(key).scan_id.nunique()
    if set(nf.index) != set(nd.index) or any(nf[i] != min(per, nd[i]) for i in nd.index):
        stop(f"repeatability check incomplete: {len(nf)} fold models with repeats, {len(nd)} with predictions")
    fmax, f95 = float(Fl.abs_diff.max()), float(Fl.abs_diff.quantile(0.95))
    if fmax > tol:
        stop(f"maximum repeat difference {fmax:.3g} above the stop limit {tol:g} (the run should have stopped)")
    Q = pd.read_csv(P / "mask_qc.csv")
    F = Q[~Q.qc_pass.astype(bool)]
    keep = [c for c in ("scan_id", "patient_id", "set", "source", "mask", "labels", "labels_ok", "lesion_voxels",
                        "not_empty", "qc_pass") if c in F.columns]
    F = F[keep].sort_values(["scan_id", "mask"]).reset_index(drop=True)
    F.to_csv(D / "qc_failures.csv", index=False)
    qsha = sha(D / "qc_failures.csv")
    psha = sha(P / "SHA256SUMS")
    files = [ln.split(None, 1) for ln in (P / "SHA256SUMS").read_text().splitlines()]
    C = pd.read_csv(P / "conditions.csv")
    t = time.strftime("%Y-%m-%d %H:%M")
    md = [f"## {t} CET: A4 record of run {a.run}: Phase A outputs hashed and mask QC failures listed (before Phase B)",
          "", "Blind: no IDH or molecular label was read on Lambda or on the Mac up to this entry. Recorded before any "
          "label is used (addendum item 1; instruction of 11 Dec 2026).", "",
          f"- Mac copy: `{D}`; PHASE_A checksums verified ({len(files)} files); {nj} job folders verified; run folders: "
          + "; ".join(f"{k}: sums {'OK' if v['sums_ok'] else 'NOT OK'}, A0 {'PASSED' if v['a0_passed'] else v['a0_passed']}, "
                      f"{v['run_done']}" for k, v in runs.items()),
          f"- **SHA-256 of PHASE_A/SHA256SUMS: `{psha}`** (binds every Phase A table below)",
          f"- examinations {C.base_scan.nunique()} ({C.groupby('set').base_scan.nunique().to_dict()}) = the frozen scan "
          f"list (final_scans.csv `{sha(Path(a.inputs) / 'final_scans.csv')}`); conditions {len(C)}; deep predictions "
          f"complete ({len(n)} model x condition cells, 15 fold models each)",
          f"- Repeatability check (amendment B; implementation addendum section 3): {len(Fl)} repeats, {len(nf)} fold "
          f"models ({per} conditions each, reverse order); **maximum |difference| {fmax:.3g}** (stop limit {tol:g}; "
          f"expected 0, as in development: 1,440 repeats, maximum 0); 95th percentile {f95:.3g}",
          "", "| PHASE_A file | SHA-256 |", "|---|---|"]
    md += [f"| {f.strip()} | `{h}` |" for h, f in files]
    md += ["", f"- Mask QC failures (fewer than 100 lesion voxels or labels outside 0-4): **{len(F)}**; list "
               f"`qc_failures.csv` SHA-256 `{qsha}`. Main analysis: each failed examination is excluded from that mask "
               "source's automatic-mask analyses (both conditions); sensitivity: included as produced.", ""]
    if len(F):
        md += ["| scan | set | mask | source | lesion voxels | labels |", "|---|---|---|---|---|---|"]
        md += [f"| {r.scan_id} | {r.set} | {r.mask} | {getattr(r, 'source', '')} | {r.lesion_voxels} | {r.labels} |"
               for r in F.itertuples()]
    md += [""]
    (D / "A4_RECORD.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    if a.dry:
        print("(dry: DECISIONS_LOG.md not changed)")
        return
    BACKUP.mkdir(exist_ok=True)
    bk = BACKUP / f"DECISIONS_LOG.before_{time.strftime('%Y%m%d_%H%M')}_A4.md"
    shutil.copy2(log, bk)
    with open(log, "a") as fh:
        fh.write("\n" + "\n".join(md) + "\n")
    print(f"appended to {log} (backup {bk})")


if __name__ == "__main__":
    main()
