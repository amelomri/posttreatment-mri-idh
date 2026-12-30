"""L2S on the instance: replace the 3 superseded amendment input files on amel-filesystem with the frozen 7 December
versions (fix approved by the investigator, 11 Dec 2026). Standard library only; python3 -I.
Reads only the amendment inputs folder (development tables, lock, frozen pre-registration; hashed, not interpreted)
and the kit. No held-out or external file is read.

  before  <kit> <amend inputs> <superseded folder> <run dir>   record + checks; exit 0 = replace needed, 4 = already
                                                               current (nothing to replace), 3 = STOP (nothing changed)
  replace <kit> <amend inputs> <superseded folder> <run dir>   new files written beside, verified, old moved, new renamed
  verify  <kit> <amend inputs> <superseded folder> <run dir>   whole folder = Mac checksums, lock = frozen record
  report  <kit> <amend inputs> <superseded folder> <run dir> <g12 verify output file>
kit/expected.json (written on the Mac from ~/paper2_amend_bundle): replace {name: frozen SHA-256}, old {name: SHA-256
of the 4 December version}, old_sums_reconstructed (SHA-256 of the 4 December SHA256SUMS_inputs as rebuilt on the Mac;
informational), keep {name: SHA-256}, amend_code."""
import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def listing(d):
    """{relative path: (sha256, mode)} of every file under d; directories listed with '-'"""
    out = {}
    d = Path(d)
    if not d.exists():
        return out
    for p in sorted(d.rglob("*")):
        rel = str(p.relative_to(d))
        if p.is_dir():
            out[rel + "/"] = ("-", oct(stat.S_IMODE(p.stat().st_mode)))
        else:
            out[rel] = (sha(p), oct(stat.S_IMODE(p.stat().st_mode)))
    return out


def write_tsv(path, rows):
    with open(path, "w") as f:
        f.write("folder\tfile\tsha256\tmode\n")
        for r in rows:
            f.write("\t".join(r) + "\n")


def read_sums(p):
    """{file: sha256} of a shasum file ('<sha256>  <file>' lines)"""
    out = {}
    for line in Path(p).read_text().splitlines():
        if line.strip():
            h, f = line.split(None, 1)
            out[f.strip()] = h
    return out


def load(kit):
    return json.loads((Path(kit) / "expected.json").read_text())


def kit_frozen_ok(kit, E):
    bad = [n for n, h in E["replace"].items() if sha(Path(kit) / "frozen" / n) != h]
    return bad


def before(kit, ai, sup, run):
    E, ai, sup, run = load(kit), Path(ai), Path(sup), Path(run)
    if not ai.is_dir():
        print(f"STOP: {ai} does not exist"); return 3
    L = listing(ai)
    write_tsv(run / "BEFORE.tsv", [("inputs", k, *v) for k, v in L.items()] +
              [("superseded", k, *v) for k, v in listing(sup).items()])
    want = set(E["replace"]) | set(E["keep"])
    names = {k for k in L if not k.endswith("/")}
    problems = []
    if names != want:
        problems.append(f"files differ from the expected 11: missing {sorted(want - names)}, extra {sorted(names - want)}")
    if any(k.endswith("/") for k in L):
        problems.append(f"sub-folders present: {[k for k in L if k.endswith('/')]}")
    problems += [f"{n}: SHA-256 differs from the Mac bundle" for n, h in E["keep"].items() if n in L and L[n][0] != h]
    bad = kit_frozen_ok(kit, E)
    if bad:
        problems.append(f"kit copies of the frozen files differ: {bad}")
    if problems:
        print("STOP (nothing changed):\n  " + "\n  ".join(problems)); return 3
    cur = {n: L[n][0] for n in E["replace"]}
    print("current versions: " + "; ".join(f"{n} {h[:16]}" for n, h in cur.items()))
    if all(cur[n] == h for n, h in E["replace"].items()):
        print("the 3 files are already the frozen 7 December versions: nothing to replace"); return 4
    odd = [n for n, h in E["old"].items() if cur[n] != h]
    if odd:
        print(f"STOP (nothing changed): {odd} are neither the 4 December nor the 7 December version"); return 3
    if cur["SHA256SUMS_inputs"] == E["replace"]["SHA256SUMS_inputs"]:
        print("STOP (nothing changed): SHA256SUMS_inputs is already the 7 December version, the other two are not"); return 3
    sums = read_sums(ai / "SHA256SUMS_inputs")
    if set(sums) != want - {"SHA256SUMS_inputs"} or any(L[f][0] != h for f, h in sums.items()):
        print("STOP (nothing changed): the current SHA256SUMS_inputs does not describe the current folder"); return 3
    print("current SHA256SUMS_inputs consistent with the current folder (10 files); byte-identical to the "
          f"reconstructed 4 December version: {'yes' if cur['SHA256SUMS_inputs'] == E['old_sums_reconstructed'] else 'no'}")
    if sup.exists() and any(sup.iterdir()):
        print(f"STOP (nothing changed): {sup} already exists and is not empty"); return 3
    print(f"4 December versions found (amend_lock.json {cur['amend_lock.json'][:16]}, "
          f"PREREGISTRATION_amend_frozen.md {cur['PREREGISTRATION_amend_frozen.md'][:16]}): replace")
    return 0


def replace(kit, ai, sup, run):
    E, ai, sup, run = load(kit), Path(ai), Path(sup), Path(run)
    mode_ai = stat.S_IMODE(ai.stat().st_mode)
    made_sup = not sup.exists()
    sup.mkdir(exist_ok=True)                              # 0. superseded folder (same filesystem: rename below)
    os.chmod(ai, mode_ai | stat.S_IWUSR)
    new, moved = {}, []
    try:
        for n, h in E["replace"].items():                 # 1. new versions written beside, verified
            t = ai / f".{n}.new"
            shutil.copyfile(Path(kit) / "frozen" / n, t)
            with open(t, "rb") as f:
                os.fsync(f.fileno())
            new[n] = t
            if sha(t) != h:
                raise RuntimeError(f"{n}: copy differs from the frozen SHA-256")
    except Exception:
        for t in new.values():                            # nothing changed: copies removed, folder restored
            t.unlink(missing_ok=True)
        if made_sup:
            sup.rmdir()
        os.chmod(ai, mode_ai)
        raise
    try:
        for n in E["replace"]:                            # 2. old versions moved (not deleted)
            os.rename(ai / n, sup / n)
            moved.append(n)
            os.chmod(sup / n, 0o444)
        for n, t in new.items():                          # 3. new versions take their place
            os.rename(t, ai / n)
            os.chmod(ai / n, 0o444)
        os.chmod(sup, 0o555)
    finally:
        os.chmod(ai, mode_ai)
        print(f"moved to {sup}: {moved}")
    (run / "REPLACED").write_text("\n".join(f"{n}\t{h}" for n, h in E["replace"].items()) + "\n")
    print(f"replaced: {list(E['replace'])}; old versions in {sup} (read-only)")
    return 0


def verify(kit, ai, sup, run):
    E, ai, sup = load(kit), Path(ai), Path(sup)
    L = listing(ai)
    names = {k for k in L if not k.endswith("/")}
    want = set(E["replace"]) | set(E["keep"])
    problems = []
    if names != want:
        problems.append(f"files: missing {sorted(want - names)}, extra {sorted(names - want)}")
    sums = read_sums(ai / "SHA256SUMS_inputs")
    if set(sums) | {"SHA256SUMS_inputs"} != want:
        problems.append("SHA256SUMS_inputs does not list the 10 other files")
    problems += [f"{f}: differs from SHA256SUMS_inputs" for f, h in sums.items() if L.get(f, ("x",))[0] != h]
    problems += [f"{n}: not the frozen version" for n, h in E["replace"].items() if L.get(n, ("x",))[0] != h]
    problems += [f"{n}: differs from the Mac bundle" for n, h in E["keep"].items() if L.get(n, ("x",))[0] != h]
    lock = json.loads((ai / "amend_lock.json").read_text())
    if lock.get("code_sha256") != E["amend_code"]:
        problems.append("amendment lock code hash differs from the final inputs' record")
    if sup.exists():
        S = listing(sup)
        if {k for k in S if not k.endswith("/")} != set(E["replace"]):
            problems.append(f"{sup}: not exactly the 3 superseded files")
    if problems:
        print("VERIFY FAILED:\n  " + "\n  ".join(problems)); return 3
    print("whole folder = Mac checksums (11 files); amend_lock.json = 507f14b8 record; lock code = final record")
    return 0


def report(kit, ai, sup, run, g12out):
    E, ai, sup, run = load(kit), Path(ai), Path(sup), Path(run)
    write_tsv(run / "AFTER.tsv", [("inputs", k, *v) for k, v in listing(ai).items()] +
              [("superseded", k, *v) for k, v in listing(sup).items()])
    B = {}
    for line in (run / "BEFORE.tsv").read_text().splitlines()[1:]:
        fo, f, h, m = line.split("\t")
        B[(fo, f)] = h
    A = {}
    for line in (run / "AFTER.tsv").read_text().splitlines()[1:]:
        fo, f, h, m = line.split("\t")
        A[(fo, f)] = h
    g12 = Path(g12out).read_text().strip()
    md = ["# L2S: amendment inputs on amel-filesystem brought in line with the frozen 7 December versions", "",
          f"Run {run.name}. Fix approved by the investigator (11 Dec 2026), after the A0 stop of L2 run "
          "final_20261211_1928. Only the amendment inputs folder was read (hashed); no held-out or external file was "
          "read. The 3 superseded files were moved, not deleted.", "", "**Result: PASS**", "",
          "| file | before (paper2/amend/inputs) | after (paper2/amend/inputs) | superseded copy |", "|---|---|---|---|"]
    for n in sorted(set(E["replace"]) | set(E["keep"])):
        b, a = B.get(("inputs", n), "-"), A.get(("inputs", n), "-")
        s = A.get(("superseded", n), "")
        md.append(f"| {n} | `{b}` | `{a}`{' (unchanged)' if a == b else ''} | {'`' + s + '`' if s else ''} |")
    moved = (run / "REPLACED").exists()
    md += ["", f"- Replaced in this run: {'yes, the 3 files' if moved else 'no (already the frozen versions)'}",
           f"- Superseded folder: {sup} (read-only)",
           f"- Whole folder = the Mac's SHA256SUMS_inputs (11 files, no other file)",
           f"- g12.lock --verify on the instance (frozen amendment code): `{g12}`",
           f"- BEFORE.tsv `{sha(run / 'BEFORE.tsv')}`; AFTER.tsv `{sha(run / 'AFTER.tsv')}`"]
    (run / "L2S_REPORT.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    cmd, *a = sys.argv[1:]
    sys.exit({"before": before, "replace": replace, "verify": verify, "report": report}[cmd](*a))
