"""Amendment section I: fills drafts/EXECUTION_SUMMARY_TEMPLATE.md with the values read from the output files ->
<final>/EXECUTION_SUMMARY_DRAFT.md. Anything it cannot read is left as "TO FILL". The result lines of section 5 are written
by hand from the report. Development outputs only (no held-out or external file is read).
  python execution_summary.py --det <run>/jobs/post__detinf --final <FINAL> [--nnunet <nnU-Net run folder on the Mac>]"""
import argparse
import glob
import hashlib
import json
import time
from pathlib import Path

import pandas as pd

H = Path.home()
PROJ = H / "paper2_radiogenomics"
TPL = PROJ / "drafts" / "EXECUTION_SUMMARY_TEMPLATE.md"
TODO = "TO FILL"


def sha(f):
    f = Path(f)
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else TODO


def jload(f):
    try:
        return json.loads(Path(f).read_text())
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--det", required=True)
    ap.add_argument("--final", required=True)
    ap.add_argument("--nnunet", default=None)
    ap.add_argument("--det-indep", default=None, help="pass d (independent masks)")
    ap.add_argument("--author", default=TODO)
    a = ap.parse_args()
    det, fin = Path(a.det), Path(a.final)
    v = dict(author=a.author, date=time.strftime("%d %B %Y"))
    fz = sorted(glob.glob(str(PROJ / "preregistration_frozen" / "AMEND_FROZEN_*.md")))
    if fz:
        t = Path(fz[-1]).read_text()
        get = lambda key: next((l.split(": ", 1)[1] for l in t.splitlines() if l.startswith(f"- {key}")), TODO)  # noqa: E731
        v.update(prereg_file=get("frozen copy (read-only)"), prereg_sha=get("frozen copy SHA-256"),
                 code_sha=get("code SHA-256"))
    lock = H / "paper2_amend_bundle" / "inputs" / "amend_lock.json"
    v["lock_sha"] = sha(lock)
    run = det.parent.parent
    v["models_sha_file"], v["models_sha_sha"] = str(run / "models_sha256.json"), sha(run / "models_sha256.json")
    tf = fin / "final_thresholds_deterministic.json"
    v["thr_file"], v["thr_sha"] = str(tf), sha(tf)
    T = jload(tf)
    if T:
        rows = ["| model | threshold (deterministic) | stage-6 value | change | source |", "|---|---|---|---|---|"]
        for m, d in T["thresholds"].items():
            f = lambda x: "n/a" if x is None else f"{x:.4f}"  # noqa: E731
            rows.append(f"| {m} | {f(d.get('threshold'))} | {f(d.get('previous_stage6'))} | {f(d.get('change'))} | "
                        f"{d.get('note') or d.get('source', '')} |")
        v["thr_table"] = "\n".join(rows)
    s = jload(det / "detinf_settings.json")
    if s:
        v["settings"] = (f"GPU {s.get('gpu')}, torch {s.get('torch')}, CUDA {s.get('cuda')}, cuDNN {s.get('cudnn')}; "
                         f"{s.get('dtype')}, autocast {s.get('autocast')}, TF32 matmul/cuDNN {s.get('tf32_matmul')}/"
                         f"{s.get('tf32_cudnn')}, deterministic algorithms {s.get('deterministic_algorithms')}, cuDNN "
                         f"deterministic {s.get('cudnn_deterministic')}, benchmark {s.get('cudnn_benchmark')}, batch "
                         f"size {s.get('batch_size')}")
    m = jload(det / "detinf_summary.json")
    if m:
        v["floor_line"] = (f"eligible-fold pass: {m['floor_n']} repeats, maximum |difference| {m['floor_max']:.3g}, "
                           f"95th percentile {m['floor_p95']:.3g}")
        mi = jload(Path(a.det_indep) / "detinf_summary.json") if a.det_indep else None
        if mi:
            v["floor_line"] += (f"; independent pass: {mi['floor_n']} repeats, maximum {mi['floor_max']:.3g}, 95th "
                                f"percentile {mi['floor_p95']:.3g}; numerical floor = {max(m['floor_max'], mi['floor_max']):.3g}")
        v["vs_stored_line"] = (f"median {m['vs_stored_median']:.3g}, 95th percentile {m['vs_stored_p95']:.3g}, maximum "
                               f"{m['vs_stored_max']:.3g}")
    if a.nnunet:
        nn = Path(a.nnunet)
        v["nn_run"] = nn.name
        ss = nn / "SHA256SUMS"
        if ss.is_file():
            v["nn_ckpt_sha"] = next((l.split()[0] for l in ss.read_text().splitlines()
                                     if l.endswith("checkpoint_final.pth")), TODO)
        rd = nn / "RUN_DONE"
        v["nn_done"] = rd.read_text().strip() if rd.is_file() else TODO
        q = nn / "masks_indep" / "qc_indep.csv"
        if q.is_file():
            Q = pd.read_csv(q)
            d = pd.to_numeric(Q.dice_whole_vs_expert, errors="coerce")
            v["qc_line"] = (f"{len(Q)} examinations of {Q.patient_id.nunique()} patients; QC passed {int(Q.qc_pass.sum())}; "
                            f"labels valid {int(Q.labels_ok.sum())}; whole-lesion Dice vs expert median {d.median():.3f} "
                            f"(IQR {d.quantile(.25):.3f}-{d.quantile(.75):.3f})")
    else:
        v.update(nn_run="not included", nn_ckpt_sha="n/a", nn_done="n/a", qc_line="not included")
    cf = fin / "deterministic_vs_mixed_precision.csv"     # written by thresholds_det.py
    if cf.is_file():
        C = pd.read_csv(cf)
        g = lambda x, d=3: "n/a" if pd.isna(x) else f"{x:.{d}f}"  # noqa: E731
        rows = ["| model | AUROC old (95% CI) | AUROC new (95% CI) | Youden old | Youden new | abs. difference median | "
                "abs. difference maximum |", "|---|---|---|---|---|---|---|"]
        for r in C.itertuples():
            rows.append(f"| {r.model} | {g(r.auroc_old)} ({g(r.auroc_old_lo)} to {g(r.auroc_old_hi)}) | {g(r.auroc_new)} "
                        f"({g(r.auroc_new_lo)} to {g(r.auroc_new_hi)}) | {g(r.youden_old, 4)} | {g(r.youden_new, 4)} | "
                        f"{r.diff_median:.2g} [{r.diff_patient_median:.2g}] | {r.diff_max:.2g} [{r.diff_patient_max:.2g}] |")
        v["oldnew_table"] = "\n".join(rows) + f"\n\nFile {cf} (SHA-256 {sha(cf)})."
    rep = fin / "REPORT_AMEND_DEV.md"
    v["report_file"], v["report_sha"] = str(rep), sha(rep)
    v.setdefault("deviations", "None. (Otherwise: each deviation with date, reason and DECISIONS_LOG entry.)")
    out = TPL.read_text()
    for k in set(__import__("re").findall(r"{{(\w+)}}", out)):
        out = out.replace("{{" + k + "}}", str(v.get(k, TODO)))
    out = out.replace("# Paper 2: execution summary", "# DRAFT, to check by hand. Paper 2: execution summary", 1)
    (fin / "EXECUTION_SUMMARY_DRAFT.md").write_text(out)
    print("written", fin / "EXECUTION_SUMMARY_DRAFT.md", "| fields left to fill:", out.count(TODO))


if __name__ == "__main__":
    main()
