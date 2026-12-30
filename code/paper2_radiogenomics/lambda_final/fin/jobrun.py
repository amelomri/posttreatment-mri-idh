"""Runs ONE claimed job, then copies its folder to amel-filesystem (checksums verified) BEFORE the claim is marked
DONE. Started by fin.runner as a subprocess (Gate 0 Python for rad__ jobs).
  python -m fin.jobrun <job id>
Exit 0: done (claims/<job>/DONE written). Exit 70: fatal (claims/<job>/FAILED). Other: failure."""
import hashlib
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

from .common import EXIT_FATAL, FatalError, local, log, now, shared, worker, write_json


def _sums(d):
    out = {}
    for p in sorted(Path(d).rglob("*")):
        if p.is_file() and p.name not in ("SHA256SUMS", "DONE"):
            out[str(p.relative_to(d))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def publish(jid, src):
    """local job folder -> shared/jobs/<jid> (copy, verify every SHA-256, then atomic rename)"""
    dst = shared() / "jobs" / jid
    tmp = shared() / "jobs" / f".{jid}.{worker()}.{int(time.time())}"
    shutil.copytree(src, tmp)
    a, b = _sums(src), _sums(tmp)
    if a != b:
        raise FatalError(f"{jid}: copy to amel-filesystem not verified")
    (tmp / "SHA256SUMS").write_text("".join(f"{h}  {f}\n" for f, h in a.items()))
    if dst.exists():                           # a folder left by an owner that died before DONE: kept aside
        os.rename(dst, shared() / "jobs" / f"_stale_{jid}_{worker()}_{int(time.time())}")
    os.rename(tmp, dst)
    (dst / "DONE").write_text(f"{worker()} {now()}\n")


def main():
    jid = sys.argv[1]
    out = local() / "jobs" / jid
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    claim = shared() / "claims" / jid
    t0 = time.time()
    try:
        kind = jid.split("__")[0]
        if kind == "mask":
            from .a1_masks import run
            run(jid, out)
        elif kind == "cond":
            from .conds import run
            run(jid, out)
        elif kind == "infer":
            from .a2_infer import run, prepare
            run(jid, out, prepare())
        elif kind == "rad":
            from .a3_radiomics import run
            run(jid, out)
        elif jid == "gather":
            from .gather import run
            run(out)
        else:
            raise FatalError(f"unknown job {jid}")
        write_json(out / "job.json", dict(job=jid, worker=worker(), seconds=round(time.time() - t0, 1),
                                          finished=now()))
        if jid != "gather":
            publish(jid, out)
        (claim / "DONE").write_text(f"{worker()} {now()}\n")
        log(f"{jid}: DONE in {time.time() - t0:.0f} s")
    except FatalError as e:
        print(e, flush=True)
        (claim / "FAILED").write_text(f"{worker()} {now()} {e.msg}\n")
        sys.exit(EXIT_FATAL)
    except Exception as e:
        traceback.print_exc()
        (claim / "FAILED").write_text(f"{worker()} {now()} {type(e).__name__}: {e}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
