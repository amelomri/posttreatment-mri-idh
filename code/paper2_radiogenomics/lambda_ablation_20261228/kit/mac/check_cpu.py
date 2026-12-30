"""Checks before launch (ABLATION_PREP.md section 3). Mac, CPU, tiny synthetic tensors only: model builds, one forward
pass, shapes, configuration parsing, the scheduler dry run, the bundle and the code hashes. No training step, no image
read, no network. Writes <kit>/CHECKS_ABLATION.md ("ALL CHECKS PASSED" or "CHECKS FAILED"; go_ablation.sh refuses to
launch without the first) and <kit>/CODE_HASHES_ABLATION.txt; work files in <kit>/CHECKS_ABLATION_work/ (not uploaded).
  ~/venvs/gate12/bin/python -I -B check_cpu.py
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import torch

H = Path.home()
KIT = Path(__file__).resolve().parents[1]
PROJECT = KIT.parent
FROZEN = H / "paper2_radiogenomics"                    # frozen project (src, configs, models) = Gates 1-2 code
G12KIT, G12IN = FROZEN / "lambda_gate12", H / "paper2_gate12_bundle/inputs"
ABLIN = H / "paper2_ablation_bundle/inputs"
WORK = KIT / "CHECKS_ABLATION_work"
WORK.mkdir(exist_ok=True)
PY = sys.executable
ABL = {"A1": "abl1_no_region_tokens", "A2": "abl2_no_absent_token", "A3": "abl3_tokens_no_transformer"}
EXPECT = {"armA": {"model.token_mixer": "transformer"},          # the new default switch only (no effect)
          "abl1_no_region_tokens": {"model.region_tokens": False, "model.token_mixer": "transformer"},
          "abl2_no_absent_token": {"model.absent_token": False, "model.token_mixer": "transformer"},
          "abl3_tokens_no_transformer": {"model.token_mixer": "mean"}}
R, EXTRA = [], []


def ok(n, name, cond, detail=""):
    R.append((n, name, bool(cond), str(detail)))
    print(f"[{n}] {'PASS' if cond else 'FAIL'} {name}  {detail}", flush=True)


def run(cmd, env=None, timeout=900):
    e = dict(os.environ, **(env or {}))
    e.pop("PYTHONPATH", None)
    return subprocess.run(cmd, capture_output=True, text=True, env=e, timeout=timeout)


def flat(d, p=""):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(flat(v, f"{p}{k}."))
        else:
            out[f"{p}{k}"] = v
    return out


DUMP = r'''
import sys, json, hashlib
sys.path.insert(0, sys.argv[1])
from g12.common import variant_config, cfg
from g12 import inputs
from g12.train import inner_split
names = json.loads(sys.argv[2])
out = {"cfg": {v: variant_config(v) for v in names}}
lab = inputs.labels("true"); yb = inputs.idh_binary(lab)
S = inputs.scans(); S = S[S.patient_id.isin(lab)]
out["inner"] = {}
for k in range(5):
    tr, va = inner_split(sorted(set(S[S.fold != k].patient_id)), yb, k)
    outer = sorted(set(S[S.fold == k].patient_id))
    out["inner"][k] = hashlib.sha256(json.dumps([tr, va, outer]).encode()).hexdigest()
C = cfg()
out.update(iv=C["inner_validation"], seeds=C["seeds"], n_folds=C["n_folds"], split=C["split_sha256"])
print("JSON" + json.dumps(out, default=str))
'''


def dump(kit, project, inp, names):
    r = run([PY, "-I", "-B", "-c", DUMP, str(kit), json.dumps(names)],
            env=dict(G12_KIT=str(kit), G12_PROJECT=str(project), G12_INPUTS=str(inp)))
    line = [l for l in r.stdout.splitlines() if l.startswith("JSON")]
    if r.returncode or not line:
        raise SystemExit(f"configuration dump failed for {kit}:\n{r.stderr[-3000:]}")
    return json.loads(line[0][4:])


def probe(name, src, models, cfg, load=None, strict=1):
    cf = WORK / f"cfg_{name}.json"
    cf.write_text(json.dumps(cfg, default=str))
    out = WORK / f"probe_{name}.pt"
    cmd = [PY, "-I", "-B", str(KIT / "mac/cpu_probe.py"), "--src", str(src), "--model-folder", str(models),
           "--cfg", str(cf), "--out", str(out)]
    if load:
        cmd += ["--load", str(WORK / f"probe_{load}.pt"), "--strict", str(strict)]
    r = run(cmd)
    if r.returncode:
        raise SystemExit(f"probe {name} failed:\n{r.stderr[-3000:]}")
    return torch.load(out, weights_only=True), json.loads((WORK / f"probe_{name}.pt.json").read_text())


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    return a.shape == b.shape and torch.equal(a, b)


def same_sd(a, b):
    return a.keys() == b.keys() and all(torch.equal(a[k], b[k]) for k in a)


def main():
    t0 = time.time()
    # ---------------------------------------------------------------- 0. the frozen reference is the Gates 1-2 code
    r = run([PY, "-I", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from g12.lock import verify; "
             "L = verify(); print(L['code_sha256'])", str(G12KIT)],
            env=dict(G12_KIT=str(G12KIT), G12_PROJECT=str(FROZEN), G12_INPUTS=str(G12IN)))
    ok(0, "frozen src + Gates 1-2 kit = the code locked for the Gates 1-2 run (gate12_lock.json verified, read-only)",
       r.returncode == 0, f"code {r.stdout.strip()[:16]}..." if r.returncode == 0 else r.stderr[-300:])
    diff_files = []
    for p in sorted((PROJECT / "src/radiogenomics").rglob("*.py")):
        rel = p.relative_to(PROJECT / "src")
        q = FROZEN / "src" / rel
        if not q.exists() or q.read_bytes() != p.read_bytes():
            diff_files.append(str(rel))
    nfro = len([p for p in (FROZEN / "src/radiogenomics").rglob("*.py")])
    ok(0, "project copy: only models/region_token.py differs from the frozen src (A3)",
       diff_files == ["radiogenomics/models/region_token.py"] and
       nfro == len(list((PROJECT / "src/radiogenomics").rglob("*.py"))), f"differs: {diff_files}")
    same_cfg = [n for n in ("configs/preprocessing.yaml", "models/nnunet_v1/plans.json", "models/nnunet_v1/dataset.json")
                if (PROJECT / n).read_bytes() == (FROZEN / n).read_bytes()]
    ok(0, "preprocessing.yaml, plans.json, dataset.json identical to the frozen project", len(same_cfg) == 3, same_cfg)
    ym = [l for l in (PROJECT / "configs/model.yaml").read_text().splitlines()
          if l not in (FROZEN / "configs/model.yaml").read_text().splitlines()]
    ok(0, "configs/model.yaml: only the line 'token_mixer: transformer' added", len(ym) == 1 and "token_mixer: transformer" in ym[0],
       ym)
    # ---------------------------------------------------------------- configurations: one named change each
    G = dump(G12KIT, FROZEN, G12IN, ["armA"])
    A = dump(KIT, PROJECT, ABLIN, ["armA"] + list(ABL.values()))
    base = flat(G["cfg"]["armA"])
    for v, exp in EXPECT.items():
        f = flat(A["cfg"][v])
        d = {k: f.get(k, "<absent>") for k in set(f) | set(base) if f.get(k, "<absent>") != base.get(k, "<absent>")}
        ok(1, f"{v}: configuration = Gates 1-2 arm A except {exp}", d == exp, d)
    ok(1, "same inner-validation patients and outer folds as Gates 1-2 (all 5 folds; hashes compared)",
       G["inner"] == A["inner"] and G["iv"] == A["iv"], f"inner_validation {A['iv']}")
    ok(1, "seeds 0-2, 5 folds, frozen split v2", A["seeds"] == [0, 1, 2] == G["seeds"] and A["n_folds"] == 5 and
       A["split"] == G["split"])
    T = A["cfg"]["abl3_tokens_no_transformer"]["train"]
    EXTRA.append(f"Training settings shared by all variants (from the merged configuration): epochs {T.get('epochs')}, "
                 f"batch {T.get('batch_size')}, lr {T.get('lr')}, weight decay {T.get('weight_decay')}, "
                 f"warm-up {T.get('warmup_epochs')} epochs, precision {T.get('amp', T.get('precision', '?'))}; "
                 f"loss {A['cfg']['abl3_tokens_no_transformer'].get('loss')}; "
                 f"crop/resize {A['cfg']['abl3_tokens_no_transformer'].get('data', {}).get('crop_size', '(preprocessing.yaml)')}; "
                 f"age input {A['cfg']['abl3_tokens_no_transformer']['model'].get('age_input')}")
    # ---------------------------------------------------------------- models: build, forward, equality (CPU, 32^3)
    FS, FM = FROZEN / "src", FROZEN / "models/nnunet_v1"
    CS, CM = PROJECT / "src", PROJECT / "models/nnunet_v1"
    cA = {v: A["cfg"][v] for v in A["cfg"]}
    nomix = lambda c: json.loads(json.dumps(c, default=str), object_hook=lambda d: {k: x for k, x in d.items() if k != "token_mixer"})
    a3t = json.loads(json.dumps(cA[ABL["A3"]], default=str))
    a3t["model"]["token_mixer"] = "transformer"
    P = {}
    P["F_armA"] = probe("F_armA", FS, FM, G["cfg"]["armA"])
    P["C_armA"] = probe("C_armA", CS, CM, cA["armA"])
    P["C_A3T"] = probe("C_A3T", CS, CM, a3t, load="F_armA")
    for k in ("A1", "A2"):
        P[f"F_{k}"] = probe(f"F_{k}", FS, FM, nomix(cA[ABL[k]]))
        P[f"C_{k}"] = probe(f"C_{k}", CS, CM, cA[ABL[k]])
    P["C_A3"] = probe("C_A3", CS, CM, cA[ABL["A3"]])
    P["C_armA_wA3"] = probe("C_armA_wA3", CS, CM, cA["armA"], load="C_A3", strict=0)
    rows = [("armA (frozen code, Gates 1-2)", P["F_armA"][1]), ("A1 no region tokens", P["C_A1"][1]),
            ("A2 no absent token", P["C_A2"][1]), ("A3 tokens, no Transformer", P["C_A3"][1])]
    for name, i in rows:
        ok(1, f"{name}: builds", i["params_total"] > 0,
           f"{i['params_total']:,} parameters ({i['params_used_by_subtype_loss']:,} reached by the subtype loss; "
           f"not reached: {', '.join(i['unused_by_subtype_loss']) or '-'})")
    EXTRA.append("| model | parameters | reached by the subtype loss | not reached (top-level modules) | Transformer blocks |")
    EXTRA.append("|---|---|---|---|---|")
    for name, i in rows:
        EXTRA.append(f"| {name} | {i['params_total']:,} | {i['params_used_by_subtype_loss']:,} | "
                     f"{', '.join(i['unused_by_subtype_loss']) or '-'} | {i['n_blocks']} |")
    for name, key in (("armA", "F_armA"), ("A1", "C_A1"), ("A2", "C_A2"), ("A3", "C_A3")):
        o, i = P[key]
        ok(2, f"{name}: one forward pass, logits (2, 3), P(IDH-mutant) = p1 + p2 in [0, 1]",
           i["logits_shape"] == [2, 3] and all(0.0 <= x <= 1.0 for x in i["pmut"]) and torch.isfinite(o["logits"]).all(),
           f"P = {', '.join(f'{x:.4f}' for x in i['pmut'])}; attn {'None' if i['attn_is_none'] else 'returned'}")
    ok(2, "A1 and A3 return attn=None; A2 returns the [CLS] attention", P["C_A1"][1]["attn_is_none"] and
       P["C_A3"][1]["attn_is_none"] and not P["C_A2"][1]["attn_is_none"])
    f, c, t = P["F_armA"][0], P["C_armA"][0], P["C_A3T"][0]
    ok(3, "A3 code with token_mixer: transformer + frozen arm A weights -> same logits, z and attention as the frozen "
          "arm A code (bit-identical)", same(f["logits"], t["logits"]) and same(f["z"], t["z"]) and same(f["attn"], t["attn"]),
       f"max |diff| logits {(f['logits'] - t['logits']).abs().max().item():.1e}; state dict loaded strictly "
       f"(missing {len(P['C_A3T'][1].get('missing', []))}, unexpected {len(P['C_A3T'][1].get('unexpected', []))})")
    ok(3, "same seed -> same initial weights and outputs as the frozen code (arm A; the copy keeps the creation and "
          "initialisation order)", same_sd(f["init_sd"], c["init_sd"]) and same(f["logits"], c["logits"]))
    for k in ("A1", "A2"):
        a, b = P[f"F_{k}"][0], P[f"C_{k}"][0]
        ok(3, f"{k}: copy and frozen code give the same initial weights and outputs (path unchanged by A3)",
           same_sd(a["init_sd"], b["init_sd"]) and same(a["logits"], b["logits"]) and same(a["attn"], b["attn"]))
    o = P["C_A2"][0]
    tok, pres = o["blk0_in"][:, 1:], o["present"]
    ok(4, "A2: every absent region enters the Transformer as an exact zero vector; present regions do not",
       bool((tok[~pres] == 0).all()) and bool((tok[pres].abs().sum(-1) > 0).all()),
       f"{int((~pres).sum())} absent tokens, max |value| {tok[~pres].abs().max().item():.1e}; "
       f"{int(pres.sum())} present tokens, min norm {tok[pres].norm(dim=-1).min().item():.3f}")
    o3, oa = P["C_A3"][0], P["C_armA_wA3"][0]
    miss = sorted(P["C_armA_wA3"][1].get("missing", []))
    ref = oa["blk0_in"][:, 1:].mean(dim=1)       # arm A's 6 region tokens (Transformer input without [CLS]), averaged
    ok(4, "A3: LayerNorm input = mean over ALL 6 region tokens built exactly as in arm A (same weights; float32 "
          "summation order differs: tolerance 1e-6)", torch.allclose(o3["norm_in"], ref, rtol=0, atol=1e-6),
       f"max |diff| {(o3['norm_in'] - ref).abs().max().item():.1e} (values up to {ref.abs().max().item():.2f})")
    ok(4, "A3 has no [CLS] token and no Transformer block; all other weights are arm A's",
       not P["C_A3"][1]["has_cls"] and P["C_A3"][1]["n_blocks"] == 0 and
       all(m == "cls" or m.startswith("blocks.") for m in miss) and "cls" in miss and
       not P["C_armA_wA3"][1].get("unexpected"), f"arm A keys absent from A3: cls + {len(miss) - 1} block weights")
    # ---------------------------------------------------------------- 5. scheduler dry run
    r = run([PY, "-I", "-B", str(KIT / "mac/dryrun_ablation.py")], timeout=1800)
    md = (KIT / "DRYRUN_ABLATION.md").read_text() if (KIT / "DRYRUN_ABLATION.md").exists() else ""
    ok(5, "scheduler dry run: 45 fits + 6 phase 2 passes listed; plans 3 / 2 / 1 instances simulated with the real "
          "claims code (DRYRUN_ABLATION.md)", r.returncode == 0 and "DRY RUN PASSED" in md,
       next((l for l in md.splitlines() if l.startswith("Queue end")), r.stderr[-300:]))
    # ---------------------------------------------------------------- 6. bundle
    r = run([PY, "-I", "-B", str(KIT / "mac/prepare_bundle_ablation.py")])
    ok(6, "bundle = 189 development patients only, every file SHA-256-identical to the Gates 1-2 bundle "
          "(BUNDLE_CHECK.md)", r.returncode == 0 and "ALL PASS" in r.stdout,
       f"{sum(l.startswith('PASS') for l in r.stdout.splitlines())} checks passed")
    # ---------------------------------------------------------------- 7. code hashes
    r = run([PY, "-I", "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); from g12.common import code_files, "
             "code_sha256, sha256\nfor n, p in code_files(): print(sha256(p), n)\nprint('TOTAL', code_sha256())", str(KIT)],
            env=dict(G12_KIT=str(KIT), G12_PROJECT=str(PROJECT), G12_INPUTS=str(ABLIN)))
    lines = r.stdout.strip().splitlines()
    total = lines[-1].split()[1] if lines and lines[-1].startswith("TOTAL") else ""
    (KIT / "CODE_HASHES_ABLATION.txt").write_text(
        f"# code hashed into ablation_lock.json (g12.common.code_files), {time.strftime('%F %T')}\n"
        + "\n".join(f"{l.split()[0]}  {l.split()[1]}" for l in lines[:-1]) + f"\n# code_sha256 {total}\n")
    ok(7, "code hashes of the new kit (CODE_HASHES_ABLATION.txt)", r.returncode == 0 and len(total) == 64,
       f"{len(lines) - 1} files, code_sha256 {total}")
    # ---------------------------------------------------------------- report
    allok = all(x[2] for x in R)
    md = [f"# Checks before launch: ablations A1, A2, A3 ({time.strftime('%F %T')})", "",
          f"Mac, CPU only, tiny synthetic tensors (2 x {P['F_armA'][1]['in_channels']} x 32^3); no training step, no image "
          f"read, no network. torch {torch.__version__}. Frozen reference: {FROZEN}/src (Gates 1-2 code, lock verified). "
          f"Code checked: code_sha256 {total}.", "",
          f"**{'ALL CHECKS PASSED' if allok else 'CHECKS FAILED'}**", "",
          "| section 3 item | check | result | detail |", "|---|---|---|---|"]
    md += [f"| {n} | {name} | {'PASS' if c else 'FAIL'} | {d.replace('|', '/')} |" for n, name, c, d in R]
    md += ["", "## Parameter counts", ""] + EXTRA[1:] + ["", EXTRA[0], "",
           f"Work files: {WORK} (cfg_*.json, probe_*.pt). Run time {time.time() - t0:.0f} s.", ""]
    (KIT / "CHECKS_ABLATION.md").write_text("\n".join(md))
    print("ALL CHECKS PASSED" if allok else "CHECKS FAILED", f"({time.time() - t0:.0f} s)")
    sys.exit(0 if allok else 1)


if __name__ == "__main__":
    main()
