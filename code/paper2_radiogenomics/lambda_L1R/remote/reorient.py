"""L1R on the instance: lossless re-orientation of the UCSD-PTGBM inputs to LPS voxel order (option 1 approved by the
investigator on 11 Dec 2026). Images and expert masks only; no label, no model. Python -I, nibabel 5.3.2, numpy 1.26.4.

  dev    <alptdg_dev_files.tsv> <gate0 data root> <run dir>
         headers only of the UCSF-ALPTDG development files: their voxel order (axcodes) must be one single order, LPS.
         -> ALPTDG_DEV_HEADERS.tsv. Exit 3 if not.
  copy   <reorient_list.tsv> <UCSD data root> <run dir> <processes>
         for each of the 890 files: the source is read-only and its SHA-256 equals the L1 manifest; source header as
         expected (ILA, 256^3, no intensity scaling); copy = nibabel as_reoriented to LPS (axis swap and flip only,
         no interpolation), qform and sform codes kept, written next to nothing else (lps/<scan_id>/<same name>); the
         copy is then re-read and verified INDEPENDENTLY of nibabel's re-orientation code:
           positions: M = inv(A_source) @ A_copy must be a signed permutation with an integer in-bounds translation,
             i.e. every copy voxel lies at exactly the physical position of one source voxel;
           values: the source array, transposed and flipped as M says, equals the copy array exactly (same dtype,
             scaled and unscaled), so every voxel keeps its value;
           axis order of the copy: LPS (= the development order from `dev`); qform = sform = the copy affine, codes as
             in the source.
         -> REORIENT_RECORD.tsv (one row per file). Exit 3 if any file fails.
  final  <reorient_list.tsv> <UCSD data root> <run dir>
         sources hashed again (unchanged = L1), copies hashed again (= record), copies made read-only;
         -> REORIENT_REPORT.md, REORIENT_SUMMARY.json. Exit 3 if anything differs.
"""
import hashlib
import json
import os
import stat
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd

TARGET = ("L", "P", "S")
SOURCE_AXCODES = ("I", "L", "A")
SHAPE = (256, 256, 256)
COLS = ["scan_id", "kind", "source", "l1_sha256", "source_sha256", "source_read_only", "source_axcodes", "source_shape",
        "source_dtype", "copy", "copy_sha256", "copy_axcodes", "copy_shape", "copy_dtype", "qform_code", "sform_code",
        "positions_identical", "values_identical", "ok", "error"]


def beat():
    hb = os.environ.get("L1R_HEARTBEAT")
    if hb:
        Path(hb).write_text(str(int(time.time())))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def axc(img):
    return tuple(nib.aff2axcodes(img.affine))


def no_scaling(img):
    """no intensity scaling on disk. nibabel moves scl_slope / scl_inter from the header to the data proxy when it
    loads a file (img.header then always says 'none'), so the proxy's values are checked: 1 and 0 (NaN on disk = 1, 0)"""
    d = img.dataobj
    return float(getattr(d, "slope", 1.0)) == 1.0 and float(getattr(d, "inter", 0.0)) == 0.0


# ---------------------------------------------------------------------------------------------------- dev
def dev(lst, root, run):
    V = pd.read_csv(lst, sep="\t")
    rows = []
    for n, r in enumerate(V.itertuples()):
        img = nib.load(str(Path(root) / r.path))          # header only (lazy); the data are never read
        h = img.header
        rows.append(dict(scan_id=r.scan_id, kind=r.kind, axcodes="".join(axc(img)),
                         shape="x".join(map(str, img.shape)),
                         voxel_mm="x".join(f"{z:g}" for z in h.get_zooms()[:3]),
                         qform_code=int(h["qform_code"]), sform_code=int(h["sform_code"])))
        if n % 100 == 0:
            beat()
    D = pd.DataFrame(rows)
    D.to_csv(Path(run) / "ALPTDG_DEV_HEADERS.tsv", sep="\t", index=False)
    ax = D.axcodes.value_counts().to_dict()
    print(f"UCSF-ALPTDG development files: {len(D)} ({D.scan_id.nunique()} examinations); axcodes {ax}; "
          f"shapes {D['shape'].value_counts().to_dict()}; voxel {D.voxel_mm.value_counts().to_dict()}")
    if list(ax) != ["".join(TARGET)]:
        print(f"STOP: the development files are not all in one voxel order {''.join(TARGET)}: {ax}")
        return 3
    return 0


# ---------------------------------------------------------------------------------------------------- copy
def check_independent(src_img, copy_img):
    """(positions_identical, values_identical, note), without nibabel's orientation functions"""
    As, Ac = src_img.affine.astype(np.float64), copy_img.affine.astype(np.float64)
    M = np.linalg.inv(As) @ Ac
    Mr = np.round(M)
    if not np.allclose(M, Mr, atol=1e-6) or not np.array_equal(Mr[3], [0, 0, 0, 1]):
        return False, False, "inv(A_source) @ A_copy is not an integer matrix"
    R, t = Mr[:3, :3].astype(int), Mr[:3, 3].astype(int)
    if not (np.all(np.abs(R).sum(0) == 1) and np.all(np.abs(R).sum(1) == 1) and set(np.unique(np.abs(R))) <= {0, 1}):
        return False, False, "not a signed permutation"
    ss, sc = src_img.shape, copy_img.shape
    axes, flips = [], []
    for b in range(3):
        a = int(np.nonzero(R[:, b])[0][0])
        sgn = int(R[a, b])
        if ss[a] != sc[b]:
            return False, False, f"axis length differs (source axis {a}, copy axis {b})"
        if (sgn == 1 and t[a] != 0) or (sgn == -1 and t[a] != ss[a] - 1):
            return False, False, f"translation out of the source grid (axis {a})"
        axes.append(a)
        if sgn == -1:
            flips.append(b)
    S, C = np.asanyarray(src_img.dataobj), np.asanyarray(copy_img.dataobj)
    St = np.transpose(S, axes)
    for b in flips:
        St = np.flip(St, axis=b)
    same = S.dtype == C.dtype and np.array_equal(St, C)
    Su, Cu = src_img.dataobj.get_unscaled(), copy_img.dataobj.get_unscaled()
    Sut = np.transpose(Su, axes)
    for b in flips:
        Sut = np.flip(Sut, axis=b)
    same_u = Su.dtype == Cu.dtype and np.array_equal(Sut, Cu)
    return True, bool(same and same_u), "" if (same and same_u) else "voxel values differ"


def one(args):
    r, root = args
    out = dict(scan_id=r["scan_id"], kind=r["kind"], source=r["source"], l1_sha256=r["l1_sha256"], copy=r["copy"],
               ok=False, error="")
    try:
        src, dst = Path(root) / r["source"], Path(root) / r["copy"]
        out["source_read_only"] = not os.access(src, os.W_OK) and not (src.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        out["source_sha256"] = sha(src)
        if out["source_sha256"] != r["l1_sha256"]:
            raise ValueError("source SHA-256 differs from the L1 manifest")
        if not out["source_read_only"]:
            raise ValueError("source is not read-only")
        s = nib.load(str(src))
        out.update(source_axcodes="".join(axc(s)), source_shape="x".join(map(str, s.shape)),
                   source_dtype=str(s.get_data_dtype()))
        if axc(s) != SOURCE_AXCODES or s.shape != SHAPE or not no_scaling(s):
            raise ValueError("source header not as in the L1 report (ILA, 256^3, no intensity scaling)")
        qc, sc = int(s.header["qform_code"]), int(s.header["sform_code"])
        T = nib.orientations.ornt_transform(nib.orientations.io_orientation(s.affine),
                                            nib.orientations.axcodes2ornt(TARGET))
        c = s.as_reoriented(T)
        c.header.set_sform(c.affine, code=sc)          # nibabel resets the codes when the affine changes: keep the source's
        c.header.set_qform(c.affine, code=qc)
        c.set_data_dtype(s.get_data_dtype())
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            raise ValueError("copy already exists")
        tmp = dst.with_name(dst.name.replace(".nii.gz", ".tmp.nii.gz"))
        nib.save(c, str(tmp))
        os.replace(tmp, dst)
        k = nib.load(str(dst))
        out.update(copy_axcodes="".join(axc(k)), copy_shape="x".join(map(str, k.shape)),
                   copy_dtype=str(k.get_data_dtype()), qform_code=int(k.header["qform_code"]),
                   sform_code=int(k.header["sform_code"]))
        hdr_ok = (axc(k) == TARGET and k.get_data_dtype() == s.get_data_dtype() and no_scaling(k)
                  and (int(k.header["qform_code"]), int(k.header["sform_code"])) == (qc, sc)
                  and np.allclose(k.header.get_qform(), k.affine, atol=1e-6)
                  and np.allclose(k.header.get_sform(), k.affine, atol=1e-6)
                  and np.allclose(k.header.get_zooms()[:3], [1, 1, 1]))
        pos, val, note = check_independent(s, k)
        out.update(positions_identical=pos, values_identical=val, copy_sha256=sha(dst))
        if not hdr_ok:
            raise ValueError("copy header: axis order, dtype, scaling, qform/sform or voxel size not as required")
        if not (pos and val):
            raise ValueError(note)
        out["ok"] = True
    except Exception as e:  # recorded; any failure stops L1R
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def copy(lst, root, run, nproc):
    L = pd.read_csv(lst, sep="\t", dtype=str)
    lps = Path(root) / "lps"
    if lps.exists() and any(p.is_file() for p in lps.rglob("*")):
        print(f"STOP: {lps} already holds files (an earlier L1R run?)")
        return 3
    rows, t0 = [], time.time()
    with Pool(int(nproc)) as p:
        for n, o in enumerate(p.imap_unordered(one, [(r, root) for r in L.to_dict("records")]), 1):
            rows.append(o)
            beat()
            if not o["ok"]:
                print(f"FAILED: {o['scan_id']} {o['kind']}: {o['error']}", flush=True)
            if n % 50 == 0 or n == len(L):
                print(f"{n}/{len(L)} files ({time.time() - t0:.0f} s)", flush=True)
                Path(run, "PROGRESS").write_text(f"{n}/{len(L)}\n")
    R = pd.DataFrame(rows, columns=COLS).sort_values(["scan_id", "kind"])
    R.to_csv(Path(run) / "REORIENT_RECORD.tsv", sep="\t", index=False)
    bad = R[~R.ok.astype(bool)]
    print(f"copies: {len(R) - len(bad)} of {len(R)} verified")
    return 3 if len(bad) or len(R) != len(L) else 0


# ---------------------------------------------------------------------------------------------------- final
def final(lst, root, run):
    L = pd.read_csv(lst, sep="\t", dtype=str)
    R = pd.read_csv(Path(run) / "REORIENT_RECORD.tsv", sep="\t", dtype=str)
    R = L[["scan_id", "kind"]].merge(R, on=["scan_id", "kind"], how="left")
    src_again, copy_again = [], []
    for n, r in enumerate(R.itertuples()):
        src_again.append(sha(Path(root) / r.source))
        copy_again.append(sha(Path(root) / r.copy))
        if n % 50 == 0:
            beat()
    R["source_sha256_end"], R["copy_sha256_end"] = src_again, copy_again
    lps = Path(root) / "lps"
    for d, _, fs in os.walk(lps):
        for f in fs:
            os.chmod(Path(d) / f, 0o444)
    for d, _, _ in sorted(os.walk(lps), key=lambda x: -len(x[0])):
        os.chmod(d, 0o555)
    extra = sorted({str(p.relative_to(root)) for p in lps.rglob("*") if p.is_file()} - set(R["copy"]))
    T = lambda c: R[c].astype(str).str.lower().eq("true")
    checks = {
        "files in the list": (len(L), 890),
        "examinations": (R.scan_id.nunique(), 178),
        "copies written and verified (ok)": (int(T("ok").sum()), len(L)),
        "source SHA-256 = L1 manifest (before)": (int((R.source_sha256 == R.l1_sha256).sum()), len(L)),
        "source SHA-256 = L1 manifest (after: originals unchanged)": (int((R.source_sha256_end == R.l1_sha256).sum()), len(L)),
        "sources read-only": (int(T("source_read_only").sum()), len(L)),
        "source voxel order ILA": (int((R.source_axcodes == "".join(SOURCE_AXCODES)).sum()), len(L)),
        "copy voxel order LPS (= UCSF-ALPTDG development)": (int((R.copy_axcodes == "".join(TARGET)).sum()), len(L)),
        "physical positions identical": (int(T("positions_identical").sum()), len(L)),
        "voxel values identical (scaled and unscaled, same dtype)": (int(T("values_identical").sum()), len(L)),
        "copy data type = source data type": (int((R.copy_dtype == R.source_dtype).sum()), len(L)),
        "copy SHA-256 unchanged after writing": (int((R.copy_sha256_end == R.copy_sha256).sum()), len(L)),
        "files in lps/ that are not in the list": (len(extra), 0),
    }
    ok = all(a == b for a, b in checks.values())
    D = pd.read_csv(Path(run) / "ALPTDG_DEV_HEADERS.tsv", sep="\t")
    R.to_csv(Path(run) / "REORIENT_RECORD.tsv", sep="\t", index=False)
    rec_sha = sha(Path(run) / "REORIENT_RECORD.tsv")
    md = ["# L1R: lossless re-orientation of the UCSD-PTGBM inputs to LPS voxel order", "",
          f"Run {Path(run).name}. Option 1 approved by the investigator (11 Dec 2026). Images and expert masks only "
          "(T1pre, T1post, T2, FLAIR, BraTS_tumor_seg of the first examination of each patient); no label, no model, "
          "nothing else. Axis swap and flip only (nibabel as_reoriented), no interpolation. The originals are "
          "untouched and read-only; the copies are in lps/<scan_id>/ under the UCSD data root, read-only.", "",
          f"**Result: {'PASS' if ok else 'FAIL'}**", "",
          "| check | value | expected |", "|---|---|---|"]
    md += [f"| {k} | {a} | {b} |" for k, (a, b) in checks.items()]
    md += ["", "## UCSF-ALPTDG development files (headers only)", "",
           f"- {len(D)} files of {D.scan_id.nunique()} development examinations: voxel order "
           f"{D.axcodes.value_counts().to_dict()}; shape {D['shape'].value_counts().to_dict()}; voxel size (mm) "
           f"{D.voxel_mm.value_counts().to_dict()}", "",
           "## Copies", "",
           f"- per kind: {R.groupby('kind').size().to_dict()}",
           f"- data type: {R.copy_dtype.value_counts().to_dict()}; shape {R.copy_shape.value_counts().to_dict()}; "
           f"qform/sform codes {R.groupby(['qform_code', 'sform_code']).size().to_dict()}",
           "- Verification, independent of nibabel's re-orientation code: inv(A_source) @ A_copy is a signed "
           "permutation with an in-bounds integer translation (every copy voxel lies at the physical position of one "
           "source voxel), and the source array transposed and flipped accordingly equals the copy array exactly.",
           "", f"REORIENT_RECORD.tsv (one row per file: source and copy SHA-256, before and after): SHA-256 `{rec_sha}`"]
    if extra:
        md += ["", "Files in lps/ not in the list: " + ", ".join(extra[:20])]
    if not ok:
        md += ["", "Failed rows:", ""] + [f"- {r.scan_id} {r.kind}: {r.error}" for r in R[~T('ok')].itertuples()][:50]
    (Path(run) / "REORIENT_REPORT.md").write_text("\n".join(md) + "\n")
    (Path(run) / "REORIENT_SUMMARY.json").write_text(json.dumps(dict(
        result="PASS" if ok else "FAIL", record_sha256=rec_sha, checks={k: list(v) for k, v in checks.items()},
        dev_axcodes=D.axcodes.value_counts().to_dict()), indent=1) + "\n")
    print("\n".join(md))
    return 0 if ok else 3


if __name__ == "__main__":
    cmd, *a = sys.argv[1:]
    sys.exit({"dev": dev, "copy": copy, "final": final}[cmd](*a))
