"""L2S, Mac only (no Lambda, no held-out or external file): builds the kit's frozen copies and expected.json from the
Mac's amendment bundle, with consistency checks, then writes SHA256SUMS_kit.

  python make_expected_L2S.py <kit> <amend bundle> <final inputs> <project>

  kit/frozen/      amend_lock.json, PREREGISTRATION_amend_frozen.md, SHA256SUMS_inputs: the 7 December versions
  kit/amend_kit/   g12, configs, remote, nnunet of lambda_amend (the amendment code hashed into the lock)
  kit/project/     src/radiogenomics/**.py, configs/{model,preprocessing}.yaml, models/nnunet_v1/{plans,dataset}.json
                   (the project files hashed into the lock; the same files the final run uploads)
  kit/expected.json  replace / old / old_sums_reconstructed / keep / amend_code
Checks (any failure: nothing written to expected.json, exit 1):
  - the bundle's SHA256SUMS_inputs lists exactly the 10 other files and all match
  - amend_lock.json = frozen_hashes.json (507f14b8...), its code hash = frozen_hashes.json (085f2845...), its prereg
    hash = PREREGISTRATION_amend_frozen.md (e5000994...), its previous_lock_sha256 = the 4 December backup (47a7c855...)
  - the 4 December lock records the 4 December prereg backup (46c80c3e...) and the same code, split and input tables
  - the code hash of kit/amend_kit + kit/project (g12.common.code_sha256, run by the caller's Python with PyYAML)
    = 085f2845..."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPLACE = ["amend_lock.json", "PREREGISTRATION_amend_frozen.md", "SHA256SUMS_inputs"]
STAMP = "20261207_100616"
OLD_PREFIX = {"amend_lock.json": "47a7c8550e10f53d", "PREREGISTRATION_amend_frozen.md": "46c80c3e424de096"}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read_sums(p):
    out = {}
    for line in Path(p).read_text().splitlines():
        if line.strip():
            h, f = line.split(None, 1)
            out[f.strip()] = h
    return out


def die(msg):
    print(f"CHECK FAILED: {msg}")
    sys.exit(1)


def copytree(src, dst, pats):
    for pat in pats:
        for p in sorted(src.glob(pat)):
            if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store":
                q = dst / p.relative_to(src)
                q.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, q)


def main(kit, bundle, final_inputs, project):
    kit, bundle, final_inputs, project = map(lambda x: Path(x).expanduser().resolve(), (kit, bundle, final_inputs, project))
    I = bundle / "inputs"
    FH = json.loads((final_inputs / "frozen_hashes.json").read_text())
    # ---- bundle consistency
    names = sorted(p.name for p in I.iterdir() if p.is_file() and p.name != ".DS_Store")
    if len(names) != 11 or not set(REPLACE) <= set(names):
        die(f"bundle inputs are not the expected 11 files: {names}")
    sums = read_sums(I / "SHA256SUMS_inputs")
    if set(sums) != set(names) - {"SHA256SUMS_inputs"}:
        die("bundle SHA256SUMS_inputs does not list the 10 other files")
    bad = [f for f, h in sums.items() if sha(I / f) != h]
    if bad:
        die(f"bundle files differ from SHA256SUMS_inputs: {bad}")
    lock_new = json.loads((I / "amend_lock.json").read_text())
    if sha(I / "amend_lock.json") != FH["amend_lock_json"]:
        die("bundle amend_lock.json differs from frozen_hashes.json")
    if lock_new["code_sha256"] != FH["amend_code"]:
        die("lock code hash differs from frozen_hashes.json")
    if lock_new["prereg_sha256"] != sha(I / "PREREGISTRATION_amend_frozen.md"):
        die("lock prereg hash differs from PREREGISTRATION_amend_frozen.md")
    # ---- the 4 December versions (backups kept on the Mac on 7 December)
    old_lock_p = bundle / f"amend_lock.before_addendum_{STAMP}.json"
    old_pre_p = bundle / f"PREREGISTRATION_amend_frozen.before_addendum_{STAMP}.md"
    old = {"amend_lock.json": sha(old_lock_p), "PREREGISTRATION_amend_frozen.md": sha(old_pre_p)}
    for n, pre in OLD_PREFIX.items():
        if not old[n].startswith(pre):
            die(f"4 December backup of {n} is {old[n][:16]}, expected {pre}")
    if lock_new.get("previous_lock_sha256") != old["amend_lock.json"]:
        die("the 7 December lock does not name the 4 December lock as previous")
    lock_old = json.loads(old_lock_p.read_text())
    if lock_old["prereg_sha256"] != old["PREREGISTRATION_amend_frozen.md"]:
        die("the 4 December lock does not record the 4 December prereg backup")
    for k in ("code_sha256", "split_sha256", "inputs"):
        if lock_old[k] != lock_new[k]:
            die(f"4 December and 7 December locks differ in {k}")
    # 4 December SHA256SUMS_inputs rebuilt: same 10 names, the two old hashes (informational, see sync.py)
    rebuilt = "".join(f"{old.get(f, h)}  {f}\n" for f, h in sorted(sums.items()))
    if "".join(f"{h}  {f}\n" for f, h in sorted(sums.items())) != (I / "SHA256SUMS_inputs").read_text():
        die("bundle SHA256SUMS_inputs is not in the '<sha256>  <file>' sorted format; cannot rebuild the old one")
    old_sums = hashlib.sha256(rebuilt.encode()).hexdigest()
    # ---- kit copies
    for sub in ("frozen", "amend_kit", "project"):
        if (kit / sub).exists():
            shutil.rmtree(kit / sub)
    (kit / "frozen").mkdir(parents=True)
    for n in REPLACE:
        shutil.copy2(I / n, kit / "frozen" / n)
        os.chmod(kit / "frozen" / n, 0o644)
    A = project / "lambda_amend"
    copytree(A, kit / "amend_kit", ["g12/*.py", "configs/*.yaml", "remote/*.sh", "remote/*.txt", "nnunet/*.py",
                                    "nnunet/*.sh", "nnunet/lists/*"])
    copytree(project, kit / "project", ["src/radiogenomics/**/*.py", "configs/model.yaml", "configs/preprocessing.yaml",
                                        "models/nnunet_v1/plans.json", "models/nnunet_v1/dataset.json"])
    env = dict(os.environ, G12_KIT=str(kit / "amend_kit"), G12_PROJECT=str(kit / "project"),
               PYTHONPATH=str(kit / "amend_kit"))
    code = subprocess.run([sys.executable, "-c", "from g12.common import code_sha256; print(code_sha256())"],
                          env=env, cwd=str(kit / "amend_kit"), capture_output=True, text=True)
    if code.returncode != 0 or code.stdout.strip() != FH["amend_code"]:
        die(f"code hash of the kit copy {code.stdout.strip()[:16]} {code.stderr.strip()[-300:]} != {FH['amend_code'][:16]}")
    E = dict(note="L2S: frozen 7 December amendment inputs (Mac bundle) and the 4 December versions they replace",
             written_from=str(bundle), replace={n: sha(I / n) for n in REPLACE}, old=old,
             old_sums_reconstructed=old_sums,
             keep={f: h for f, h in sorted(sums.items()) if f not in REPLACE}, amend_code=FH["amend_code"])
    (kit / "expected.json").write_text(json.dumps(E, indent=1) + "\n")
    # ---- SHA256SUMS_kit (every kit file except itself, caches, .DS_Store)
    files = sorted(str(p.relative_to(kit)) for p in kit.rglob("*")
                   if p.is_file() and p.name not in ("SHA256SUMS_kit", ".DS_Store") and "__pycache__" not in p.parts)
    (kit / "SHA256SUMS_kit").write_text("".join(f"{sha(kit / f)}  {f}\n" for f in files))
    print(f"checks passed; kit code hash {FH['amend_code'][:16]} (= lock); frozen copies:")
    for n, h in E["replace"].items():
        print(f"  {n}: 7 Dec {h[:16]}  (4 Dec {old.get(n, old_sums)[:16]}{' rebuilt' if n == 'SHA256SUMS_inputs' else ''})")
    print(f"keep: {len(E['keep'])} files; SHA256SUMS_kit: {len(files)} files, "
          f"{sha(kit / 'SHA256SUMS_kit')}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
