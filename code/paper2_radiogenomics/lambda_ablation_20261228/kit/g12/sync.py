"""Copy the run folder (instance disk) to amel-filesystem with checksums; restore it at a restart.

sync(): every new or changed file is copied to <dst>/<path>.part, its SHA-256 compared with the source, then renamed
into place; <dst>/SHA256SUMS lists every file copied so far (sha256sum format). A file that changes while it is
copied (a log being appended) is retried at the next sync. --final also re-reads every destination file and checks
it against SHA256SUMS. Excluded: nnunet_inputs/ (links and a subtraction channel, rebuilt), *.tmp*, *.part.

  python -m g12.sync [--final] [--restore]
"""
import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

from .common import env_path, log, run_dir

EXCLUDE_DIRS = {"nnunet_inputs", "__pycache__"}


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def _files(src):
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for f in files:
            if ".tmp" in f or f.endswith(".part") or f in ("STOP", "run.pid", "deadman.pid"):
                continue
            yield Path(root) / f


def sync(src=None, dst=None, final=False):
    src, dst = Path(src or run_dir()), Path(dst or env_path("G12_PERSIST"))
    dst.mkdir(parents=True, exist_ok=True)
    mf = dst / ".sync_manifest.json"
    man = json.loads(mf.read_text()) if mf.exists() else {}
    t0, n_new, n_skip, bytes_ = time.time(), 0, 0, 0
    for p in sorted(_files(src)):
        rel = str(p.relative_to(src))
        try:
            stt = p.stat()
        except FileNotFoundError:
            continue
        key = [stt.st_size, int(stt.st_mtime)]
        if man.get(rel, {}).get("key") == key and (dst / rel).exists():
            continue
        try:
            h_src = _sha(p)
            d = dst / rel
            d.parent.mkdir(parents=True, exist_ok=True)
            part = d.with_name(d.name + ".part")
            shutil.copyfile(p, part)
            if _sha(part) != h_src or p.stat().st_size != stt.st_size:
                part.unlink(missing_ok=True)
                n_skip += 1            # changed while copied: next time
                continue
            os.replace(part, d)
            man[rel] = {"key": key, "sha": h_src}
            n_new += 1
            bytes_ += stt.st_size
        except FileNotFoundError:
            continue
    tmp = mf.with_name(mf.name + ".part")
    tmp.write_text(json.dumps(man))
    os.replace(tmp, mf)
    with open(dst / "SHA256SUMS.part", "w") as f:
        for rel in sorted(man):
            f.write(f"{man[rel]['sha']}  {rel}\n")
    os.replace(dst / "SHA256SUMS.part", dst / "SHA256SUMS")
    msg = f"sync: {n_new} files copied ({bytes_ / 2**20:.0f} MB), {n_skip} retried later, {len(man)} in SHA256SUMS, " \
          f"{time.time() - t0:.0f} s"
    if final:
        bad = [rel for rel in man if not (dst / rel).exists() or _sha(dst / rel) != man[rel]["sha"]]
        msg += f"; final check: {len(man) - len(bad)} of {len(man)} files verified" + (f", MISMATCH {bad[:5]}" if bad else "")
        (dst / "SYNC_VERIFIED.txt").write_text(f"{time.strftime('%F %T')} {msg}\n")
        log(msg)
        return not bad
    log(msg)
    return True


def restore(src=None, dst=None):
    """amel-filesystem -> instance disk at a restart (finished jobs and checkpoints are not repeated)"""
    src, dst = Path(src or env_path("G12_PERSIST")), Path(dst or run_dir())
    if not src.exists():
        return 0
    n = 0
    for p in _files(src):
        rel = p.relative_to(src)
        if rel.name in (".sync_manifest.json", "SHA256SUMS", "SYNC_VERIFIED.txt"):
            continue
        d = dst / rel
        if not d.exists() or d.stat().st_size != p.stat().st_size:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, d)
            n += 1
    log(f"restore: {n} files from {src}")
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args()
    if a.restore:
        restore()
    else:
        ok = sync(final=a.final)
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
