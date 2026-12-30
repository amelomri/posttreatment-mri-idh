"""Builds records/records_sha256.tsv for the copy kit (Mac only; contacts nothing; reads only checksum lists, never a
data file). One line per file recorded in a run record, as a path under amel-filesystem:
  path <TAB> sha256 <TAB> source <TAB> class
class: frozen (frozen evaluation records and data checksums) or run (SHA256SUMS written by a run at its last sync).
  python3 -I make_records.py <kit folder>"""
import csv
import json
import sys
from pathlib import Path

H = Path.home()
KIT = Path(sys.argv[1]).resolve()
rows = []


def add(path, sha, source, cls):
    path = path.strip()
    if path.startswith("./"):
        path = path[2:]
    assert len(sha) == 64 and all(c in "0123456789abcdef" for c in sha), (source, path, sha)
    assert "\t" not in path and "\n" not in path and not path.startswith("/"), (source, path)
    rows.append((path, sha, source, cls))


def sums(file, prefix, source, cls):
    n = 0
    for line in Path(file).read_text().splitlines():
        if not line.strip():
            continue
        h, f = line.split(None, 1)
        f = f.strip().lstrip("*")
        f = f[2:] if f.startswith("./") else f
        add(prefix + f, h, source, cls)
        n += 1
    return n


counts = {}
# frozen evaluation records
for line in (H / "paper2_radiogenomics/lambda_backup/manifest.tsv").read_text().splitlines()[1:]:
    p, h, _, _ = line.split("\t")
    add(p, h, "final checkpoints (models_final.json / nnunet_sha256.json, final lock d66d4cd5)", "frozen")
counts["checkpoints"] = 81
counts["final inputs"] = sums(H / "paper2_final_bundle/inputs/SHA256SUMS_inputs", "paper2/final/L2/inputs/",
                              "final inputs (SHA256SUMS_inputs 480abd0b)", "frozen")
freeze = sorted((H / "paper2_final_prelaunch").glob("code_freeze_*/kit_files_sha256.txt"))[-1]
counts["final code"] = sums(freeze, "paper2/final/L2/code/kit/", f"final code freeze ({freeze.parent.name})", "frozen")
counts["amend inputs"] = sums(H / "paper2_amend_bundle/inputs/SHA256SUMS_inputs", "paper2/amend/inputs/",
                              "amendment inputs (lock 507f14b8)", "frozen")
E = json.loads((H / "paper2_radiogenomics/lambda_L2S/expected.json").read_text())
add("paper2/amend/inputs/SHA256SUMS_inputs", E["replace"]["SHA256SUMS_inputs"], "amendment inputs (lock 507f14b8)", "frozen")
for n, h in E["old"].items():
    add(f"paper2/amend/inputs_superseded_20261207/{n}", h, "superseded 4 Dec amendment files (L2S)", "frozen")
add("paper2/amend/inputs_superseded_20261207/SHA256SUMS_inputs", E["old_sums_reconstructed"],
    "superseded 4 Dec amendment files (L2S)", "frozen")
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/checksums"
counts["ALPTDG data"] = sums(G0 / "SHA256SUMS_data", "paper2/gate0/", "ALPTDG data upload (Gate 0 v6 checksums)", "frozen")
counts["PDGM data"] = sums(G0 / "PDGM_SHA256SUMS", "paper2/gate0/", "PDGM data (Gate 0 v6 checksums)", "frozen")
counts["Gate 0 inputs"] = sums(G0 / "SHA256SUMS_inputs", "paper2/gate0/", "Gate 0 inputs (Gate 0 v6 checksums)", "frozen")
L1 = H / "paper2_final_results/L1/L1_20261211_1534"
for pkg in ("images_segmentations", "brats_gli2024_test"):
    counts[f"UCSD {pkg}"] = sums(L1 / f"SHA256SUMS_{pkg}.txt", f"paper2/final/ucsd_ptgbm/{pkg}/",
                                 f"UCSD-PTGBM package {pkg} (L1 per-file SHA256SUMS)", "frozen")
n = 0
with open(H / "paper2_final_results/L1R/L1R_20261211_1845/REORIENT_RECORD.tsv", newline="") as f:
    for r in csv.DictReader(f, delimiter="\t"):
        add("paper2/final/ucsd_ptgbm/" + r["copy"], r["copy_sha256"], "UCSD LPS copies (L1R record 898661e8)", "frozen")
        n += 1
counts["UCSD LPS copies"] = n

# run records (SHA256SUMS written by each run at its last sync)
RUNS = [
    ("paper2_gate0_lambda/gate0prep_20261128_1210/outputs", "paper2/gate0/runs/gate0prep_20261128_1210/outputs/"),
    ("paper2_gate0_lambda/gate0v6_20261129_1213/outputs", "paper2/gate0/runs/gate0v6_20261129_1213/outputs/"),
    ("paper2_gate12_results/gate12_20261130_1451/run", "paper2/gate12/runs/gate12_20261130_1451/"),
    ("paper2_gate12_results/helpers/runs/gate12_20261130_1451_w1", "paper2/gate12w/runs/gate12_20261130_1451_w1/"),
    ("paper2_gate12_results/helpers/runs/gate12_20261130_1451_w2", "paper2/gate12w/runs/gate12_20261130_1451_w2/"),
    ("paper2_gate12_results/helpers/runs/gate12_20261130_1451_w3", "paper2/gate12w/runs/gate12_20261130_1451_w3/"),
    ("paper2_gate12_results/helpers/merged_lambda", "paper2/gate12w/merged/"),
    ("paper2_stage6_results/stage6_20261202_1959/run", "paper2/stage6/runs/stage6_20261202_1959/"),
    ("paper2_stage6_results/stage6_20261202_2025/run", "paper2/stage6/runs/stage6_20261202_2025/"),
    ("paper2_stage6_results/helpers/runs/stage6_20261202_2025_w1", "paper2/stage6w/runs/stage6_20261202_2025_w1/"),
    ("paper2_stage6_results/helpers/runs/stage6_20261202_2025_w2", "paper2/stage6w/runs/stage6_20261202_2025_w2/"),
    ("paper2_amend_results/amend_20261204_1440/run", "paper2/amend/runs/amend_20261204_1440/"),
    ("paper2_amend_results/amendindep_20261205_1503/run", "paper2/amend/runs/amendindep_20261205_1503/"),
    ("paper2_amend_results/nnunet_runs/nnunet_20261204_1850", "paper2/amend/nnunet_runs/nnunet_20261204_1850/"),
    ("paper2_amend_results/nnunet_runs/nnunet_20261204_2303", "paper2/amend/nnunet_runs/nnunet_20261204_2303/"),
    ("paper2_final_results/L2/final_20261211_1928/runs/final_20261211_1928_main", "paper2/final/L2/runs/final_20261211_1928_main/"),
    ("paper2_final_results/L2/final_20261211_1928/runs/final_20261211_1928_w1", "paper2/final/L2/runs/final_20261211_1928_w1/"),
]
for local, prefix in RUNS:
    counts[prefix] = sums(H / local / "SHA256SUMS", prefix, f"run record {prefix.rstrip('/')}/SHA256SUMS", "run")

out = KIT / "records" / "records_sha256.tsv"
out.parent.mkdir(parents=True, exist_ok=True)
with open(out, "w") as f:
    f.write("path\tsha256\tsource\tclass\n")
    for r in rows:
        f.write("\t".join(r) + "\n")
dup = {}
for p, h, s, c in rows:
    dup.setdefault(p, set()).add(h)
conflict = [p for p, hs in dup.items() if len(hs) > 1]
print(f"{len(rows)} records ({len(dup)} distinct paths; {len(conflict)} paths with two different recorded SHA-256)")
for k, v in counts.items():
    print(f"  {v:6d}  {k}")
if conflict:
    print("paths recorded twice with different SHA-256 (the later record wins only for information):")
    for p in conflict[:20]:
        print("  ", p)
