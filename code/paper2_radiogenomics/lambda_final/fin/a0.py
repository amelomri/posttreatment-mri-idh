"""A0 gate, on EVERY instance, before any held-out or external file is read. Any failure stops the instance.
  1. GPU: NVIDIA A100-SXM4-40GB (the type of passes c and d).
  2. Amendment lock 507f14b8… (file SHA-256 and `g12.lock --verify`: frozen amendment code 085f2845…, pre-registration
     copy, split, development inputs) and the final lock (fin.lock: this kit's code, inputs_final, Gate 0 kit).
  3. Every checkpoint re-hashed: 75 deep fold models, the five nnU-Net folds, the independent nnU-Net.
  4. amel-filesystem holds no held-out or external prediction or feature outside the known areas (fin.fscheck).
  5. Re-inference of 3 development patients through the final code path (conditions from the expert and Stage 4
     masks -> npz -> rule-B inference by the patient's own outer-fold models, arm A, arm C, robust, imaging-only):
     every probability (p_mut, p0, p1, p2) must equal pass c exactly (difference 0). Multi-task: the expert condition,
     visit 1, vs its stored Gates 1-2 out-of-fold probability (no deterministic reference exists), |diff| <= 0.02.
  6. Radiomics environment: Gate 0 package versions, and the expert-mask features of 1 development examination
     re-extracted with the Phase A code must equal the Gate 0 development table (relative difference <= 1e-9:
     |a - b| <= 1e-9 * max(1, |b|); features reach 1e10) (fin.a0_rad, Gate 0 Python).
  python -m fin.a0 <out folder> <run id>     -> A0_REPORT.md, a0_result.json (passed true/false)"""
import os

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
import subprocess
import sys
import traceback
from pathlib import Path

import pandas as pd

from .common import (AMEND_KIT, FatalError, beat, cfg, env_path, home, inputs, local, log, now, read_json,
                     rehearsal, sha256, write_json)


def gpu():
    import torch
    name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none"
    ok = "A100-SXM4-40GB" in name or (rehearsal() and name == "none")
    return ok, name


def locks():
    H = read_json(inputs() / "frozen_hashes.json")
    gi = env_path("G12_INPUTS")
    got = sha256(gi / "amend_lock.json")
    if got != H["amend_lock_json"]:
        return False, f"amend_lock.json SHA-256 {got[:16]} != {H['amend_lock_json'][:16]}"
    L = read_json(gi / "amend_lock.json")
    if L["code_sha256"] != H["amend_code"]:
        return False, "amendment lock code hash differs from the record"
    r = subprocess.run([sys.executable, "-m", "g12.lock", "--verify"], cwd=str(AMEND_KIT), capture_output=True,
                       text=True, env=dict(os.environ, PYTHONPATH=str(AMEND_KIT)))
    if r.returncode != 0:
        return False, f"g12.lock --verify failed: {(r.stdout + r.stderr).strip()[-400:]}"
    from .lock import verify
    try:
        F = verify()
    except FatalError as e:
        return False, e.msg
    return True, f"amendment lock OK ({r.stdout.strip()}); final lock OK (code {F['code_sha256'][:16]}…)"


def checkpoints():
    M = read_json(inputs() / "models_final.json")
    bad, n = [], 0
    for v, d in M.items():
        for key, x in d.items():
            n += 1
            f = home() / x["path"] / "best.pt"
            h = sha256(f) if f.exists() else "missing"
            if h != x["sha256"]:
                bad.append(f"{v} {key}: {h[:16]}")
            beat(f"A0 checkpoints {n}")
    N = read_json(inputs() / "nnunet_sha256.json")
    for k in range(5):
        n += 1
        f = env_path("G12_NNUNET") / f"fold_{k}" / "checkpoint_final.pth"
        h = sha256(f) if f.exists() else "missing"
        if h != N[f"fold_{k}"]:
            bad.append(f"nnU-Net fold {k}: {h[:16]}")
    f = env_path("FIN_INDEP") / "fold_all" / "checkpoint_final.pth"
    n += 1
    h = sha256(f) if f.exists() else "missing"
    if h != N["independent"]:
        bad.append(f"independent nnU-Net: {h[:16]}")
    return not bad, f"{n} checkpoints re-hashed; mismatches: {bad or 'none'}"


def reinfer(out):
    """the 3 development patients through the final code path; exact equality with pass c"""
    from g12.detinf import deterministic
    from .a2_infer import device, score
    from .conds import build_npz, one
    from .scans import a0_scans
    A = a0_scans()
    ref = pd.read_csv(inputs() / "a0_reference.csv", float_precision="round_trip")
    s4 = env_path("FIN_STAGE4")
    data = env_path("FIN_DATA")
    rows, base = [], {}
    cdir = local() / "a0" / "conds"
    for r in A.to_dict("records"):
        info = read_json(s4 / r["scan_id"] / "info.json")
        if info["source"] != r["eligible_source"] or info.get("tta"):
            raise FatalError(f"A0: Stage 4 mask of {r['scan_id']} from {info['source']} (eligible {r['eligible_source']})")
        mdir = local() / "a0" / "masks" / r["scan_id"]
        mdir.mkdir(parents=True, exist_ok=True)
        if not (mdir / "auto.nii.gz").exists():
            os.symlink(s4 / r["scan_id"] / "auto.nii.gz", mdir / "auto.nii.gz")
        b = dict(r)
        for k in ("t1n", "t1c", "t2w", "t2f", "expert_mask"):
            b[k] = str(data / r[k])
        b["brain_mask"] = None
        b["set"] = "a0_dev"
        base[r["scan_id"]] = b
        rr = dict(b, set="alptdg_heldout")                 # same branch as a held-out examination: expert + auto
        c, _ = one(dict(rr, eligible_source=r["eligible_source"]), str(local() / "a0" / "masks"), str(cdir),
                   kinds_override=[("auto", "")])
        rows += c
    C = pd.DataFrame(rows).sort_values("scan_id").reset_index(drop=True)
    C["set"] = "a0_dev"
    want = set(ref.scan_id)
    if set(C.scan_id) != want:
        raise FatalError(f"A0: conditions differ from pass c: extra {sorted(set(C.scan_id) - want)[:5]}, "
                         f"missing {sorted(want - set(C.scan_id))[:5]}")
    npz = local() / "a0" / "npz"
    build_npz(C, base, cdir, npz)
    deterministic()
    dev = device()
    P = []
    fold_of = dict(zip(A.patient_id, A.fold))
    for v in cfg()["variants"]:
        for k in sorted(set(fold_of.values())):
            Ck = C[C.patient_id.map(fold_of) == k].reset_index(drop=True)
            for s in range(3):
                p, _ = score(Ck, v, k, s, npz, dev, floor=False)
                P.append(p)
                beat(f"A0 {v} f{k}_s{s}")
    P = pd.concat(P, ignore_index=True)
    m = P.merge(ref, on=["scan_id", "variant", "seed"], suffixes=("", "_ref"))
    if len(m) != len(ref):
        raise FatalError(f"A0: {len(m)} of {len(ref)} reference predictions matched")
    d = max(float((m[c] - m[f"{c}_ref"]).abs().max()) for c in ("p_mut", "p0", "p1", "p2"))
    m.to_csv(out / "a0_reinference.csv", index=False)
    # multi-task: expert condition, visit 1
    mt = cfg()["multitask"]["variant"]
    E = C[(C.condition == "expert") & (C.visit == 1)].reset_index(drop=True)
    Q = []
    M = read_json(inputs() / "models_final.json")[mt]
    for k in sorted(set(fold_of.values())):
        Ek = E[E.patient_id.map(fold_of) == k].reset_index(drop=True)
        for s in range(3):
            p, _ = score(Ek, mt, k, s, npz, dev, floor=False)
            o = pd.read_csv(home() / M[f"f{k}_s{s}"]["path"] / "oof_predictions.csv")
            o = o.assign(p_stored=o.p1 + o.p2)[["scan_id", "p_stored"]]
            Q.append(p.merge(o, left_on="base_scan", right_on="scan_id", suffixes=("", "_o")))
    Q = pd.concat(Q, ignore_index=True)
    Q.to_csv(out / "a0_multitask.csv", index=False)
    dm = float((Q.p_mut - Q.p_stored).abs().max())
    tol = cfg()["a0"]
    ok = d <= tol["tolerance"] and dm <= tol["multitask_tolerance"] and len(Q) == len(E) * 3
    if rehearsal():                                    # Mac: stand-in models on the CPU; exactness is an A100 check
        ok = len(Q) == len(E) * 3
        return ok, (f"REHEARSAL (stand-in models, CPU): code path run, {len(m)} predictions matched by key; differences "
                    f"vs pass c {d:.3g} / multi-task {dm:.3g} not tested here")
    return ok, (f"{len(m)} predictions (4 models x 3 seeds x {len(C)} conditions of {A.patient_id.nunique()} patients): "
                f"max |difference| vs pass c = {d:.3g} (required {tol['tolerance']}); multi-task {len(Q)} predictions, "
                f"max |difference| vs stored = {dm:.3g} (required <= {tol['multitask_tolerance']})")


def radiomics(out):
    py = os.environ.get("FIN_G0_PY")
    if not py:
        return False, "Gate 0 Python (FIN_G0_PY) not set"
    r = subprocess.run([py, "-m", "fin.a0_rad", str(out)], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=os.environ.get("FIN_G0_PYTHONPATH", "")))
    msg = (r.stdout.strip().splitlines() or ["(no output)"])[-1]
    return r.returncode == 0, msg if r.returncode == 0 else (r.stdout + r.stderr)[-600:]


def main():
    out, run_id = Path(sys.argv[1]), sys.argv[2]
    out.mkdir(parents=True, exist_ok=True)
    res, lines, passed = {}, [], True
    steps = [("1 GPU type", lambda: gpu()), ("2 locks", locks), ("3 checkpoints", checkpoints),
             ("4 amel-filesystem", lambda: _fs(out, run_id)), ("5 re-inference (3 development patients)",
                                                              lambda: reinfer(out)),
             ("6 radiomics environment", lambda: radiomics(out))]
    for name, fn in steps:
        log(f"A0 {name}")
        try:
            ok, msg = fn()
        except SystemExit as e:
            ok, msg = False, str(e)
        except Exception as e:
            ok, msg = False, f"{type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}"
        res[name] = dict(passed=bool(ok), detail=str(msg))
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {str(msg).splitlines()[0][:300]} |")
        log(f"A0 {name}: {'PASS' if ok else 'FAIL'}: {msg}")
        if not ok:
            passed = False
            break                                          # stop at the first failure
    write_json(out / "a0_result.json", dict(passed=passed, written=now(), steps=res))
    (out / "A0_REPORT.md").write_text("\n".join([f"# A0 gate ({now()}, worker {os.environ.get('FIN_WORKER', '?')})",
                                                 "", f"**{'PASSED' if passed else 'FAILED'}**", "",
                                                 "| step | result | detail |", "|---|---|---|"] + lines) + "\n")
    sys.exit(0 if passed else 1)


def _fs(out, run_id):
    from .fscheck import run
    r, bad = run(out, run_id)
    return r["passed"], (f"{r['files_walked']} files walked; known areas {r['known_areas']}; flagged {r['flagged']}, "
                         f"not allowed {r['not_allowed']}" + (f": {bad.path.tolist()[:5]}" if len(bad) else ""))


if __name__ == "__main__":
    main()
