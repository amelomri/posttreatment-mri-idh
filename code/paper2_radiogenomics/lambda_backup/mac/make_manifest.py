"""Checkpoint backup manifest (Mac only; contacts nothing). The 81 checkpoints the final evaluation needs: 75 deep fold
models (best.pt; models_final.json), the five nnU-Net folds and the independent nnU-Net (nnunet_sha256.json), each with
its frozen SHA-256, as paths under ~/amel-filesystem. Built from the frozen final records (final lock d66d4cd5...) and
cross-checked against the run records on the Mac (sync manifests of Gates 1-2 and Stage 6; SHA256SUMS of the
independent nnU-Net run). Only checkpoint files can enter the manifest (fixed path patterns): no held-out or external
file.
  python -I make_manifest.py --write <kit>/manifest.tsv    build
  python -I make_manifest.py --check <kit>/manifest.tsv    rebuild and compare (go_backup.sh, before any launch)"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

H = Path.home()
FINAL = H / "paper2_final_bundle/inputs"
FINAL_LOCK_SHA = "d66d4cd53179f007b0daa635917de2f8630ea3da9b8bd4cfc4c3b651c28993d8"
RUN_FINAL = H / "paper2_radiogenomics/lambda_final/remote/run_final.sh"
NNUNET_SRC = "brats/run_kit_main/models/nnUNetTrainer_BratsV1__nnUNetPlans__3d_fullres"       # run_final.sh, SRC
INDEP = "paper2/amend/nnunet_runs/nnunet_20261204_2303/model"                                  # run_final.sh, FIN_INDEP
INDEP_SUMS = H / "paper2_amend_results/nnunet_runs/nnunet_20261204_2303/SHA256SUMS"
DEEP = re.compile(r"^paper2/(gate12|gate12w|stage6|stage6w)/runs/[A-Za-z0-9_]+/jobs/"
                  r"train__(armA|armC|robust|imaging_only|multitask)__true__f[0-4]_s[0-2]/best\.pt$")
NN = {f"{NNUNET_SRC}/fold_{k}/checkpoint_final.pth" for k in range(5)} | {f"{INDEP}/fold_all/checkpoint_final.pth"}
HEADER = "path\tsha256\tbytes\tkind"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def allowed(rel):
    return bool(DEEP.match(rel)) or rel in NN


def sync_manifest(rel):
    """the Mac copy of the run's .sync_manifest.json and the key of the file in it (jobs/.../best.pt)"""
    m = re.match(r"^paper2/(gate12|stage6)(w?)/runs/([^/]+)/(jobs/.+)$", rel)
    stage, w, run, rest = m.groups()
    base = H / f"paper2_{stage}_results"
    return (base / "helpers/runs" / run if w else base / run / "run") / ".sync_manifest.json", rest


def build():
    assert sha(FINAL / "final_lock.json") == FINAL_LOCK_SHA, "final_lock.json is not the frozen final lock"
    lock = json.loads((FINAL / "final_lock.json").read_text())
    assert sha(FINAL / "SHA256SUMS_inputs") == lock["inputs_sums_sha256"], "SHA256SUMS_inputs differs from the lock"
    sums = {}
    for line in (FINAL / "SHA256SUMS_inputs").read_text().splitlines():
        h, f = line.split(None, 1)
        sums[f.strip().lstrip("*").lstrip("./")] = h
    for f in ("models_final.json", "nnunet_sha256.json"):
        assert sha(FINAL / f) == sums[f], f"{f} differs from SHA256SUMS_inputs"
    rf = RUN_FINAL.read_text()
    assert f"$FS/{NNUNET_SRC}" in rf and f"$FS/{INDEP}" in rf, "nnU-Net paths differ from run_final.sh"

    rows, cache = [], {}
    for v, d in json.loads((FINAL / "models_final.json").read_text()).items():
        for key, x in d.items():
            rel = x["path"].removeprefix("amel-filesystem/") + "/best.pt"
            assert x["path"].startswith("amel-filesystem/paper2/") and allowed(rel), f"unexpected path {rel}"
            mf, k = sync_manifest(rel)
            if mf not in cache:
                cache[mf] = json.loads(mf.read_text())
            e = cache[mf].get(k)
            assert e and e["sha"] == x["sha256"], f"{v} {key}: run record differs from models_final.json"
            rows.append((rel, x["sha256"], str(e["key"][0]), f"deep {v} {key}"))
    N = json.loads((FINAL / "nnunet_sha256.json").read_text())
    for k in range(5):
        rows.append((f"{NNUNET_SRC}/fold_{k}/checkpoint_final.pth", N[f"fold_{k}"], "-", f"nnU-Net fold {k}"))
    ind = [ln.split()[0] for ln in INDEP_SUMS.read_text().splitlines() if ln.endswith("./model/fold_all/checkpoint_final.pth")]
    assert ind == [N["independent"]], "independent nnU-Net: run SHA256SUMS differs from nnunet_sha256.json"
    rows.append((f"{INDEP}/fold_all/checkpoint_final.pth", N["independent"], "-", "independent nnU-Net"))

    assert len(rows) == 81 and len({r[0] for r in rows}) == 81, f"{len(rows)} rows (81 expected, unique)"
    assert all(allowed(r[0]) and re.fullmatch(r"[0-9a-f]{64}", r[1]) for r in rows)
    return HEADER + "\n" + "\n".join("\t".join(r) for r in rows) + "\n"


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write")
    g.add_argument("--check")
    a = ap.parse_args()
    text = build()
    if a.write:
        Path(a.write).write_text(text)
        print(f"manifest written: 81 checkpoints -> {a.write}")
    else:
        if Path(a.check).read_text() != text:
            sys.exit("manifest differs from the frozen records")
        print("manifest = frozen records (81 checkpoints)")


if __name__ == "__main__":
    main()
