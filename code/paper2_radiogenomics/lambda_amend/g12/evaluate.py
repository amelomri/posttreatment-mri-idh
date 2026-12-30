"""REPORT_AMEND_RUN.md (main run, at its end): what ran where, the separation audits, the fold-mask QC, the RQ3 expert
check and the XAI output. No statistics here: the RQ3 / XAI / robust-model analysis is done on the Mac from all run
folders (mac/report_amend.py), with the radiomics part (mac/rq3_radiomics.py).

  python -m g12.evaluate amend
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .common import now, read_json, run_dir


def fmt(x, d=3):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{d}f}"


def runtime_cost():
    p = run_dir() / "state.json"
    if not p.exists():
        return "runtime and cost: not available"
    s = read_json(p)
    return (f"instance {s.get('instance_type', '?')}, {fmt(s.get('elapsed_hours'), 2)} h since launch, about "
            f"${fmt(s.get('cost_usd'), 2)} at ${fmt(s.get('price_per_hour'), 2)}/h (state of {s.get('updated', '?')})")


def amend():
    R = run_dir()
    md = ["# REPORT STAGE 6 (development part): run record of the main run", "", f"written {now()}", ""]
    M = read_json(R / "models.json") if (R / "models.json").exists() else {}
    md += ["## Models used for RQ3 / XAI (job folders on amel-filesystem)", ""]
    bad = 0
    for v, d in M.items():
        n_ok = 0
        for key, f in sorted(d.items()):
            a = Path(f) / "audit.json"
            ok = (Path(f) / "DONE").exists() and a.exists() and not read_json(a)["violation"]
            n_ok += ok
            bad += not ok
        md.append(f"- {v}: {n_ok} of {len(d)} runs finished with a clean separation audit")
    md += ["", "## Fold-model masks (this instance's jobs)", ""]
    for q in sorted((R / "masks").glob("qc_*.csv")):
        Q = pd.read_csv(q)
        md.append(f"- {q.stem}: {len(Q)} examinations, QC passed {int(Q.qc_pass.sum())}, median whole-lesion Dice "
                  f"vs expert {fmt(pd.to_numeric(Q.dice_whole_vs_expert, errors='coerce').median())}")
    rq = R / "jobs" / "post__rq3"
    md += ["", "## RQ3 inference", ""]
    if (rq / "DONE").exists():
        K = pd.read_csv(rq / "rq3_expert_check.csv")
        C = pd.read_csv(rq / "rq3_conditions.csv")
        E = pd.read_csv(rq / "rq3_errors.csv")
        md += [f"- {E.patient_id.nunique()} patients, {len(E)} examinations, {len(C)} mask conditions "
               f"({', '.join(f'{k} {v}' for k, v in C.condition.str.split('_').str[0].value_counts().items())})",
               f"- examinations with a missed small ET: {int(E.missed_small_ET.sum())}; with a false ET: "
               f"{int(E.false_ET.sum())}",
               f"- expert condition vs stored out-of-fold probability: max |difference| "
               f"{fmt(K.max_abs_diff.max(), 4)} over {len(K)} models (tolerance in configs/amend.yaml)"]
    else:
        md.append("- not finished")
    xa = R / "jobs" / "post__xai"
    md += ["", "## XAI inference", "", "- " + ("region ablation written (xai_region_ablation.csv)"
                                              if (xa / "DONE").exists() else "not finished")]
    di = R / "jobs" / "post__detinf"
    md += ["", "## Deterministic re-inference (amendment B)", ""]
    if (di / "DONE").exists():
        d = json.loads((di / "detinf_summary.json").read_text())
        st = json.loads((di / "detinf_settings.json").read_text())
        md += [f"- {d['conditions']} mask conditions; settings: {st}",
               f"- repeated pass: max |diff| {d['floor_max']:.3e} over {d['floor_n']} repeats (numerical floor)",
               f"- expert condition vs stored out-of-fold (old mixed-precision path): median {d['vs_stored_median']:.2e}, "
               f"95th percentile {d['vs_stored_p95']:.2e}, max {d['vs_stored_max']:.2e}"]
    else:
        md.append("- not run in this run")
    md += ["", "## Runtime and cost", "", runtime_cost(), ""]
    (R / "REPORT_AMEND_RUN.md").write_text("\n".join(md))
    return bad == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["amend"])
    ap.parse_args()
    print({"amend": amend()})


if __name__ == "__main__":
    main()
