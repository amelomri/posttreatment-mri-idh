"""L1 format check of the two UCSD-PTGBM packages (on the instance; images and segmentations only).

No model is run. No clinical or molecular file is read. NIfTI images: header only, plus a gzip integrity read (the
compressed stream is decompressed to nothing and its CRC checked). Segmentation files: header and, if requested, the
set of distinct label values (no voxel counts, no volumes).

  python -I l1_check.py listing  <listing.json> <out.tsv> <recursive 0|1>   exit 3: a name outside the allowed types
                                                                             exit 4: listing incomplete (top level only,
                                                                                     with folders)
  python -I l1_check.py ondisk   <package dir> <listing.tsv|-> <out.tsv>     exit 3: disallowed file on disk;
                                                                             exit 5: a listed file missing / size differs
  python -I l1_check.py archives <package dir> <out dir> <key>               exit 3: disallowed member (not extracted)
  python -I l1_check.py manifest <package dir> <out dir> <key>               SHA256SUMS_<key>.txt, manifest_<key>.tsv
  python -I l1_check.py nifti    <package dir> <out dir> <key> <label values 0|1>   nifti_<key>.tsv
  python -I l1_check.py report   <run dir> <run id> <key>...                 L1_REPORT.md, package_sha256.tsv

Allowed file types in a package: .nii / .nii.gz, archives (.zip .tar .tgz .tar.gz; their member names are checked the
same way before extraction) and system files (.DS_Store, ._*, Thumbs.db). Extra types only through L1_ALLOW_EXT
(e.g. ".json"), set by the investigator after seeing the names. Everything else stops L1 unopened.
"""
import collections
import concurrent.futures as cf
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import tarfile
import time
import zipfile
from pathlib import Path, PurePosixPath

NIFTI = (".nii.gz", ".nii")
ARCHIVES = (".tar.gz", ".tgz", ".tar", ".zip")
SYSTEM = re.compile(r"^(\.DS_Store|Thumbs\.db|\._.*)$")
EXTRA = tuple(e.strip().lower() for e in os.environ.get("L1_ALLOW_EXT", "").split(",") if e.strip())
UCSD_RE = re.compile(r"UCSD-PTGBM-(\d{4})(?:[_-](\d{2}))?")
BRATS_RE = re.compile(r"BraTS-GLI-(\d{5})-(\d{3})")
SEG_WORD = re.compile(r"(^|[_\-. ])(roi|tct|ect|nect)([_\-. ]|$)")


def beat(n=[0]):
    """heartbeat for the stuck-run guard (every 20 files)"""
    n[0] += 1
    hb = os.environ.get("L1_HEARTBEAT")
    if hb and n[0] % 20 == 0:
        Path(hb).write_text(str(int(time.time())))


def kind_of(name):
    b = PurePosixPath(name).name
    lo = b.lower()
    if SYSTEM.match(b):
        return "system"
    if lo.endswith(NIFTI):
        return "nifti"
    if lo.endswith(ARCHIVES):
        return "archive"
    if EXTRA and lo.endswith(EXTRA):
        return "allowed_extra"
    return "DISALLOWED"


def ids_of(rel):
    """(scheme, patient id, time-point id, suffix) from a relative path; suffix = file name minus ID and extension"""
    base = PurePosixPath(rel).name
    stem = re.sub(r"(\.nii\.gz|\.nii)$", "", base, flags=re.I)
    for scheme, rx, fmt in (("brats", BRATS_RE, lambda m: (f"BraTS-GLI-{m[1]}", f"BraTS-GLI-{m[1]}-{m[2]}")),
                            ("ucsd", UCSD_RE, lambda m: (f"UCSD-PTGBM-{m[1]}",
                                                         f"UCSD-PTGBM-{m[1]}_{m[2]}" if m[2] else ""))):
        m = rx.search(stem)
        if m:
            p, t = fmt(m)
            return scheme, p, t, stem[m.end():].lstrip("_-. ") or stem[:m.start()].rstrip("_-. ")
        m = rx.search(rel)                       # ID only in a folder name
        if m:
            p, t = fmt(m)
            return scheme, p, t, stem
    return "", "", "", stem


SEG_DIR = re.compile(r"^(seg|segs|segmentation|segmentations|mask|masks|label|labels)$", re.I)


def is_seg(rel, suffix):
    """segmentation file: its suffix names a mask, or its own folder is exactly a mask folder (a package folder such
    as "Images_and_Segmentations" does not count)"""
    lo = suffix.lower()
    parent = PurePosixPath(rel).parent.name
    return ("seg" in lo or "mask" in lo or "label" in lo or bool(SEG_WORD.search(lo)) or bool(SEG_DIR.match(parent)))


def write_tsv(path, rows, cols):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_tsv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


# ------------------------------------------------------------------------------------------------------- listing
def cmd_listing(js, out, recursive):
    raw = Path(js).read_text()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("[")                   # tolerate status lines before the JSON array
        data = json.loads(raw[start:]) if start >= 0 else []
    if isinstance(data, dict):
        data = data.get("items") or data.get("data") or [data]
    rows = []
    for it in data:
        p = str(it.get("path") or it.get("name") or "")
        t = str(it.get("type") or "")
        rows.append(dict(path=p, type=t, size=it.get("size", ""),
                         kind="directory" if t == "directory" else kind_of(p)))
    write_tsv(out, rows, ["path", "type", "size", "kind"])
    files = [r for r in rows if r["kind"] != "directory"]
    dirs = [r for r in rows if r["kind"] == "directory"]
    bad = [r["path"] for r in files if r["kind"] == "DISALLOWED"]
    tot = sum(int(r["size"]) for r in files if str(r["size"]).isdigit())
    print(f"listing: {len(files)} files, {len(dirs)} folders, {tot / 1e9:.2f} GB; kinds "
          f"{dict(collections.Counter(r['kind'] for r in files))}")
    if bad:
        print("DISALLOWED names (not downloaded, not opened):", *bad[:50], sep="\n  ")
        sys.exit(3)
    if not int(recursive) and dirs:
        print("only the top level could be listed and it has folders: the content cannot be checked before download")
        sys.exit(4)
    if not files:
        print("empty listing")
        sys.exit(4)


# --------------------------------------------------------------------------------------------------------- on disk
def walk(pkg):
    pkg = Path(pkg)
    out = []
    for root, dirs, files in os.walk(pkg, followlinks=False):
        dirs.sort()
        for f in sorted(files):
            fp = Path(root) / f
            out.append((fp.relative_to(pkg).as_posix(), fp))
    return out


def cmd_ondisk(pkg, listing, out):
    disk = walk(pkg)
    rows = [dict(path=r, size=(p.lstat().st_size if not p.is_symlink() else -1),
                 kind="SYMLINK" if p.is_symlink() else kind_of(r)) for r, p in disk]
    write_tsv(out, rows, ["path", "size", "kind"])
    bad = [r["path"] for r in rows if r["kind"] in ("DISALLOWED", "SYMLINK")]
    rc = 0
    if listing != "-" and Path(listing).exists():
        lst = [r for r in read_tsv(listing) if r["kind"] != "directory"]
        by_name = collections.defaultdict(list)          # on-disk files by file name: (relative path, size)
        for r in rows:
            by_name[PurePosixPath(r["path"]).name].append((r["path"], int(r["size"])))

        def found(lp, size):                              # same size, and the paths agree up to a top folder
            lp = lp.lstrip("/")
            return any((size is None or sz == size) and (rel == lp or rel.endswith("/" + lp) or lp.endswith("/" + rel))
                       for rel, sz in by_name[PurePosixPath(lp).name])
        miss = [r["path"] for r in lst
                if not found(r["path"], int(r["size"]) if str(r["size"]).isdigit() else None)]
        print(f"on disk: {len(rows)} files; listed: {len(lst)}; listed files missing or of another size: {len(miss)}")
        if miss:
            print(*miss[:30], sep="\n  ")
            rc = 5
    else:
        print(f"on disk: {len(rows)} files (no listing to compare)")
    if bad:
        print("DISALLOWED files on disk (left unopened):", *bad[:50], sep="\n  ")
        rc = 3
    sys.exit(rc)


# -------------------------------------------------------------------------------------------------------- archives
def safe(name):
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts


def cmd_archives(pkg, outdir, key):
    arcs = [(r, p) for r, p in walk(pkg) if kind_of(r) == "archive"]
    rows, bad = [], []
    for rel, p in arcs:
        if rel.lower().endswith(".zip"):
            with zipfile.ZipFile(p) as z:
                names = [i.filename for i in z.infolist() if not i.is_dir()]
        else:
            with tarfile.open(p) as t:
                names = [m.name for m in t.getmembers() if m.isfile()]
        for n in names:
            k = kind_of(n)
            rows.append(dict(archive=rel, member=n, kind=k, safe_path=safe(n)))
            if k == "DISALLOWED" or not safe(n):
                bad.append(f"{rel}: {n}")
    write_tsv(Path(outdir) / f"archives_{key}.tsv", rows, ["archive", "member", "kind", "safe_path"])
    if bad:
        print("DISALLOWED or unsafe archive members (nothing extracted):", *bad[:50], sep="\n  ")
        sys.exit(3)
    for rel, p in arcs:                          # extract next to the package: <package>__extracted/<archive>/
        dest = Path(str(pkg).rstrip("/") + "__extracted") / rel
        dest.mkdir(parents=True, exist_ok=True)
        if rel.lower().endswith(".zip"):
            with zipfile.ZipFile(p) as z:
                for i in z.infolist():
                    if not i.is_dir():
                        z.extract(i, dest)
                        beat()
        else:
            with tarfile.open(p) as t:
                for m in t.getmembers():
                    if m.isfile():
                        t.extract(m, dest, set_attrs=False)
                        beat()
        print(f"extracted {rel} -> {dest}")
    print(f"archives: {len(arcs)}; members {len(rows)}")


# -------------------------------------------------------------------------------------------------------- manifest
def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(8 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cmd_manifest(pkg, outdir, key):
    files = [(r, p) for r, p in walk(pkg) if not p.is_symlink()]
    res = {}
    with cf.ThreadPoolExecutor(16) as ex:
        futs = {ex.submit(sha256, p): r for r, p in files}
        for fu in cf.as_completed(futs):
            res[futs[fu]] = fu.result()
            beat()
    sums = Path(outdir) / f"SHA256SUMS_{key}.txt"
    sums.write_text("".join(f"{res[r]}  ./{r}\n" for r, _ in files))   # check with: cd <package> && sha256sum -c
    rows = []
    for r, p in files:
        scheme, pid, tid, suf = ids_of(r)
        k = kind_of(r)
        rows.append(dict(path=r, size=p.stat().st_size, sha256=res[r], kind=k, id_scheme=scheme, patient_id=pid,
                         timepoint_id=tid, suffix=suf, segmentation=int(k == "nifti" and is_seg(r, suf))))
    write_tsv(Path(outdir) / f"manifest_{key}.tsv", rows,
              ["path", "size", "sha256", "kind", "id_scheme", "patient_id", "timepoint_id", "suffix", "segmentation"])
    print(f"manifest {key}: {len(rows)} files, {sum(r['size'] for r in rows) / 1e9:.2f} GB; package SHA-256 "
          f"(of SHA256SUMS_{key}.txt) {hashlib.sha256(sums.read_bytes()).hexdigest()}")


# ----------------------------------------------------------------------------------------------------------- NIfTI
def one_nifti(args):
    path, rel, seg, want_labels = args
    import nibabel as nib
    import numpy as np
    out = dict(path=rel, segmentation=seg, gzip_ok="", error="")
    try:
        if path.lower().endswith(".gz"):
            with gzip.open(path, "rb") as f:            # full read: CRC and length are checked at the end
                while f.read(16 << 20):
                    pass
            out["gzip_ok"] = 1
        img = nib.load(path)
        h = img.header
        out.update(shape="x".join(map(str, img.shape)),
                   voxel_mm="x".join(f"{z:.4g}" for z in h.get_zooms()[:3]),
                   dtype=str(h.get_data_dtype()),
                   qform_code=int(h["qform_code"]), sform_code=int(h["sform_code"]),
                   axcodes="".join(nib.aff2axcodes(img.affine)),
                   affine=json.dumps(np.round(img.affine, 3).tolist()))
        if seg and want_labels:
            v = np.unique(np.asanyarray(img.dataobj))
            out["label_values"] = " ".join(str(int(x)) if float(x).is_integer() else f"{float(x):.4g}" for x in v[:64])
            if len(v) > 64:
                out["label_values"] += f" ... ({len(v)} values)"
    except Exception as e:                              # recorded, never fatal for the other files
        out["error"] = f"{type(e).__name__}: {e}"[:300]
        if out["gzip_ok"] == "" and path.lower().endswith(".gz"):
            out["gzip_ok"] = 0
    return out


def cmd_nifti(pkg, outdir, key, want_labels):
    man = [r for r in read_tsv(Path(outdir) / f"manifest_{key}.tsv") if r["kind"] == "nifti"]
    jobs = [(str(Path(pkg) / r["path"]), r["path"], int(r["segmentation"]), int(want_labels)) for r in man]
    rows = []
    with cf.ProcessPoolExecutor(max(1, min(16, (os.cpu_count() or 2) - 2))) as ex:
        for o in ex.map(one_nifti, jobs, chunksize=4):
            rows.append(o)
            beat()
    write_tsv(Path(outdir) / f"nifti_{key}.tsv", rows,
              ["path", "segmentation", "gzip_ok", "shape", "voxel_mm", "dtype", "qform_code", "sform_code", "axcodes",
               "label_values", "affine", "error"])
    print(f"NIfTI {key}: {len(rows)} files, {sum(1 for r in rows if r['error'])} with errors, "
          f"{sum(1 for r in rows if r['gzip_ok'] == 0)} gzip failures, {sum(1 for r in rows if r['segmentation'])} "
          f"segmentation files")


# ---------------------------------------------------------------------------------------------------------- report
def table(counter, head, n=25):
    lines = [f"| {head} | files |", "|---|---|"]
    for k, v in counter.most_common(n):
        lines.append(f"| {k if k != '' else '(empty)'} | {v} |")
    if len(counter) > n:
        lines.append(f"| ... {len(counter) - n} more | |")
    return lines


def cmd_report(rundir, run_id, keys):
    rd = Path(rundir)
    md = [f"# L1 report: UCSD-PTGBM download and format check ({run_id})", "",
          "Images and segmentations only. No model was run, no clinical or molecular file was downloaded or read. "
          "NIfTI: header and gzip integrity; segmentation files: header and distinct label values only. The ID "
          "comparison with the frozen clinical table (ID columns only) is made on the Mac (check_ids_L1.py).", ""]
    shas = []
    for key in keys:
        mf = rd / f"manifest_{key}.tsv"
        if not mf.exists():
            md += [f"## {key}", "", "not checked (no manifest)", ""]
            continue
        man = read_tsv(mf)
        nif = read_tsv(rd / f"nifti_{key}.tsv") if (rd / f"nifti_{key}.tsv").exists() else []
        psha = hashlib.sha256((rd / f"SHA256SUMS_{key}.txt").read_bytes()).hexdigest()
        shas.append(dict(package=key, files=len(man), bytes=sum(int(r["size"]) for r in man), package_sha256=psha))
        kinds = collections.Counter(r["kind"] for r in man)
        pats = {(r["id_scheme"], r["patient_id"]) for r in man if r["patient_id"]}
        tps = {(r["id_scheme"], r["timepoint_id"]) for r in man if r["timepoint_id"]}
        md += [f"## {key}", "",
               f"- files: {len(man)}, {sum(int(r['size']) for r in man) / 1e9:.2f} GB; kinds: {dict(kinds)}",
               f"- package SHA-256 (SHA-256 of SHA256SUMS_{key}.txt, one line per file sorted by path): `{psha}`",
               f"- IDs: {len(pats)} patients, {len(tps)} time points; schemes "
               f"{dict(collections.Counter(s for s, _ in pats))}; files without an ID: "
               f"{sum(1 for r in man if not r['patient_id'])}", ""]
        other = [r["path"] for r in man if r["kind"] != "nifti"]
        if other:
            md += ["Files other than NIfTI (not opened):", ""] + [f"- {p}" for p in other[:40]] + [""]
        by_tp = collections.defaultdict(set)
        for r in man:
            if r["kind"] == "nifti" and r["timepoint_id"]:
                by_tp[r["timepoint_id"]].add(r["suffix"] + (" [seg]" if r["segmentation"] == "1" else ""))
        md += ["### Files per time point (suffix after the ID; [seg] = treated as a segmentation file)", ""]
        md += table(collections.Counter(" + ".join(sorted(s)) for s in by_tp.values()), "set of suffixes", 15) + [""]
        md += table(collections.Counter(r["suffix"] + (" [seg]" if r["segmentation"] == "1" else "")
                                        for r in man if r["kind"] == "nifti"), "suffix", 40) + [""]
        if nif:
            img = [r for r in nif if r["segmentation"] == "0"]
            seg = [r for r in nif if r["segmentation"] == "1"]
            for lbl, part in (("images", img), ("segmentation files", seg)):
                md += [f"### NIfTI headers, {lbl} ({len(part)})", ""]
                for col in ("shape", "voxel_mm", "dtype", "axcodes", "qform_code", "sform_code"):
                    md += table(collections.Counter(r[col] for r in part), col, 8) + [""]
            md += ["### Segmentation files: distinct label values", ""]
            md += table(collections.Counter(r["label_values"] for r in seg), "label values", 15) + [""]
            md += ["### Affines (rounded to 0.001 mm)", ""]
            md += table(collections.Counter(r["affine"] for r in nif), "affine", 6) + [""]
            err = [r for r in nif if r["error"] or r["gzip_ok"] == "0"]
            md += [f"### Read errors: {len(err)}", ""] + [f"- {r['path']}: gzip_ok={r['gzip_ok']} {r['error']}"
                                                          for r in err[:40]] + [""]
    write_tsv(rd / "package_sha256.tsv", shas, ["package", "files", "bytes", "package_sha256"])
    md += ["## Package SHA-256", "", "| package | files | GB | SHA-256 of the per-file SHA256SUMS |", "|---|---|---|---|"]
    md += [f"| {s['package']} | {s['files']} | {s['bytes'] / 1e9:.2f} | `{s['package_sha256']}` |" for s in shas]
    (rd / "L1_REPORT.md").write_text("\n".join(md) + "\n")
    print(f"report written: {rd / 'L1_REPORT.md'}")


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    c = a[0]
    if c == "listing":
        cmd_listing(a[1], a[2], a[3])
    elif c == "ondisk":
        cmd_ondisk(a[1], a[2], a[3])
    elif c == "archives":
        cmd_archives(a[1], a[2], a[3])
    elif c == "manifest":
        cmd_manifest(a[1], a[2], a[3])
    elif c == "nifti":
        cmd_nifti(a[1], a[2], a[3], a[4])
    elif c == "report":
        cmd_report(a[1], a[2], a[3:])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
