"""Stage-6 numbers (mixed-precision inference; REPORT_STAGE6_DEV.md of 3 December 2026) vs the deterministic re-inference
(amendment B, pass c). Eligible-fold masks, development patients, first examination. Mac only, development tables.
  RQ3 combined effect (automatic minus expert mask) and attributable effects (one error corrected minus the automatic mask:
  restore missed ET, relabel false ET, overall = both pooled per patient) for arm A and the robust model; region ablation
  of arm A (ET, NETC, SNFH and the other regions).
Same functions as the stage-6 report (report_amend.py = report_stage6.py): rq3_model, oof, fold_thresholds. Thresholds:
stage 6 from the stored out-of-fold predictions (as in its report); deterministic from the deterministic expert-condition
predictions (as amend_analyses.py). The stage-6 values are recomputed from the stage-6 run files and must equal the
stage-6 report; "overall" is not in the stage-6 report and is computed here the same way for both.
  python stage6_vs_det.py --detinf <pass c post__detinf> --s6-roots <stage-6 main run> <helper runs> \
      --s6-report <REPORT_STAGE6_DEV.md> --amend-report <REPORT_AMEND_DEV.md> --out <FINAL>"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import amend_analyses as AA
import report_amend as R6
from g12 import stats as S

B, SEED = 2000, 2026
f3, fci = R6.f3, R6.fci


def mean_seeds(f):
    D = pd.read_csv(f)
    D = D.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()
    return D.rename(columns={"variant": "model", "p_mut": "p"})


def rq3(Pm, thr, y):
    o, att = R6.rq3_model(Pm, thr, y, 1)
    pooled = Pm.assign(condition=Pm.condition.str.replace(r"^relabelET_", "restoreET_x", regex=True))
    att["overall"] = R6.rq3_model(pooled, thr, y, 1)[1]["restoreET"]          # both corrections pooled, same code
    return o, att


def ablation(X, y):
    X = X[X.visit == 1].groupby(["patient_id", "region"]).apply(lambda g: (g.p_ablated - g.p_full).mean()).rename("d")
    out = {}
    for (reg, g) in X.reset_index().groupby("region"):
        yy, d = g.patient_id.map(y).to_numpy(), g.d.to_numpy()
        ix = S.boot_idx(yy, B, SEED)
        out[reg] = dict(n=len(d), mean=S.ci([d[i].mean() for i in ix], d.mean()),
                        abs=S.ci([np.abs(d[i]).mean() for i in ix], np.abs(d).mean()), mut=d[yy == 1].mean(),
                        wt=d[yy == 0].mean())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--detinf", required=True)
    ap.add_argument("--s6-roots", nargs="+", required=True)
    ap.add_argument("--s6-report", required=True)
    ap.add_argument("--amend-report", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    L = pd.read_csv(R6.INP / "labels_dev.csv")
    y = dict(zip(L.patient_id, L.idh_binary))
    roots = [Path(r) for r in a.s6_roots]
    s6main = roots[0]
    P6 = mean_seeds(s6main / "jobs/post__rq3/rq3_predictions.csv")
    PD = mean_seeds(Path(a.detinf) / "detinf_predictions.csv")
    thr6 = {"armA": R6.fold_thresholds(R6.oof("armA", [R6.G12]), y), "robust": R6.fold_thresholds(R6.oof("robust", roots), y)}
    s6txt, amtxt = Path(a.s6_report).read_text(), Path(a.amend_report).read_text()
    rows, md, bad = [], [], []
    lab = {"restoreET": "attributable: restore missed small ET", "relabelET": "attributable: relabel false ET",
           "overall": "attributable: overall (restore + relabel pooled)"}
    for m in ("armA", "robust"):
        r6 = rq3(P6[P6.model == m], thr6[m], y)
        rd = rq3(PD[PD.model == m], AA.thresholds(PD, m, y), y)
        # checks: stage 6 reproduces its report; deterministic combined effect = amendment report section C (eligible fold)
        c6 = f"{fci(r6[0]['mean_abs'])} | {r6[0]['cross']} | {r6[0]['corrections']} | {r6[0]['errors']} |"
        cd = f"{fci(rd[0]['mean_abs'])} | {rd[0]['cross']} | {rd[0]['corrections']} | {rd[0]['errors']} |"
        bad += [] if f"| {m} | 94 (53) |" in s6txt and c6 in s6txt else [f"stage-6 combined {m}: {c6}"]
        bad += [] if cd in amtxt else [f"deterministic combined {m}: {cd}"]
        for k in ("restoreET", "relabelET"):
            t = r6[1][k]
            s = (f"| {m} | {k} | {t['n_cond']} ({t['n_pat']}) | {f3(t['median_d'])} | {fci(t['mean_abs'])} | {t['cross']} | "
                 f"{t['corrections']} | {t['errors']} |")
            bad += [] if s in s6txt else [f"stage-6 attributable: {s}"]
        items = [("RQ3 combined effect (automatic minus expert)", r6[0], rd[0], f"{r6[0]['n']} patients")] + \
                [(lab[k], r6[1][k], rd[1][k], f"{rd[1][k]['n_cond']} conditions ({rd[1][k]['n_pat']} patients)")
                 for k in ("restoreET", "relabelET", "overall")]
        for name, s, d, n in items:
            rows.append(dict(block="RQ3", model=m, item=name, n=n,
                             stage6_mean_abs_dp=s["mean_abs"][0], stage6_ci_low=s["mean_abs"][1], stage6_ci_high=s["mean_abs"][2],
                             det_mean_abs_dp=d["mean_abs"][0], det_ci_low=d["mean_abs"][1], det_ci_high=d["mean_abs"][2],
                             stage6_crossings=s["cross"], stage6_corrections=s["corrections"], stage6_new_errors=s["errors"],
                             det_crossings=d["cross"], det_corrections=d["corrections"], det_new_errors=d["errors"]))
            md.append(f"| {name} | {'arm A' if m == 'armA' else 'robust'} | {n} | mean abs dp {fci(s['mean_abs'])}; "
                      f"{s['cross']} / {s['corrections']} / {s['errors']} | mean abs dp {fci(d['mean_abs'])}; "
                      f"{d['cross']} / {d['corrections']} / {d['errors']} |")
    X6 = ablation(pd.read_csv(s6main / "jobs/post__xai/xai_region_ablation.csv"), y)
    XD = pd.read_csv(Path(a.detinf) / "detinf_ablation.csv")
    XD = ablation(XD[XD.variant == "armA"], y)
    for reg in ("ET", "NETC", "SNFH", "RC", "ring", "whole"):
        s, d = X6[reg], XD[reg]
        chk = f"| {reg} | {fci(s['mean'])} | {fci(s['abs'])} | {f3(s['mut'])} | {f3(s['wt'])} |"
        bad += [] if chk in s6txt else [f"stage-6 ablation: {chk}"]
        bad += [] if f"| {reg} | {d['n']} (102) | {fci(d['mean'])} | {fci(d['abs'])} |" in amtxt else [f"det ablation {reg}"]
        rows.append(dict(block="region ablation", model="armA", item=reg, n=f"{d['n']} patients",
                         stage6_mean_dp=s["mean"][0], stage6_ci_low=s["mean"][1], stage6_ci_high=s["mean"][2],
                         det_mean_dp=d["mean"][0], det_ci_low=d["mean"][1], det_ci_high=d["mean"][2],
                         stage6_mean_dp_mut=s["mut"], stage6_mean_dp_wt=s["wt"], det_mean_dp_mut=d["mut"], det_mean_dp_wt=d["wt"]))
        md.append(f"| region ablation {reg} | arm A | {d['n']} patients | mean dp {fci(s['mean'])}; IDH-mut {f3(s['mut'])}, "
                  f"IDH-wt {f3(s['wt'])} | mean dp {fci(d['mean'])}; IDH-mut {f3(d['mut'])}, IDH-wt {f3(d['wt'])} |")
    if bad:
        raise SystemExit("CHECK FAILED (not written):\n  " + "\n  ".join(bad))
    out = Path(a.out) / "stage6_vs_deterministic.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    print("checks passed: stage-6 values equal REPORT_STAGE6_DEV.md; deterministic combined effects and ablation equal "
          "REPORT_AMEND_DEV.md")
    print("| quantity | model | n | stage 6 (sent 3 December) | deterministic (pass c) |\n|---|---|---|---|---|")
    print("\n".join(md))
    print("written", out)


if __name__ == "__main__":
    main()
