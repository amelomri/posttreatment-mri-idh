"""Pre-registered addendum to Gates 1 and 2 (PREREGISTRATION.md "Addendum to Gates 1 and 2", frozen 2026-12-01
11:40:13 CET, SHA-256 cbe42173...), computed on the Mac from the merged out-of-fold predictions. Descriptive only: the
Gate 1 and Gate 2 decisions are in REPORT_GATE1.md / REPORT_GATE2.md and do not depend on anything here.
  1. arm A vs radiomics+age__nested and vs volumetric+age__logreg (AUROC, paired difference, 95% CI, DeLong);
  2. volumetric+age__logreg vs radiomics+age__nested (paired difference, 95% CI, DeLong);
  3. time-since-surgery strata (first post-treatment examination; <= / > the median of the development patients, the
     same split as Gate 0, 730 days): AUROC of arm A, radiomics+age, volumetric+age and the paired differences of arm A;
     Gate 2: ICC(2,1) of arms A, B and C between the two post-treatment examinations.
Same statistics as Gate 1: first post-treatment examination, arm A = mean probability over seeds 0-2, Gate 0 out-of-fold
predictions, paired patient-level bootstrap (2000, stratified by IDH; within a stratum, stratified within it), DeLong.
Time since surgery comes from the Gate 0 strata table (clinical, never a model input; not uploaded to the instances).

  python mac/addendum_gate12.py --run ~/paper2_gate12_results/MERGED [--strata <strata_dev.parquet>]
"""
import argparse
import os
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
os.environ.setdefault("G12_INPUTS", str(Path.home() / "paper2_gate12_bundle" / "inputs"))
STRATA = Path.home() / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables/strata_dev.parquet"
RAD, VOL = "radiomics+age__nested", "volumetric+age__logreg"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="merged run folder (jobs/<run>/oof_predictions.csv ...)")
    ap.add_argument("--strata", default=str(STRATA))
    a = ap.parse_args()
    os.environ["G12_RUN"] = str(Path(a.run).expanduser())
    import numpy as np
    import pandas as pd
    from g12 import evaluate as E, inputs, stats as S
    from g12.common import cfg, now, run_dir
    fmt, fci = E.fmt, E.fci
    C = cfg()
    B, seed = C["statistics"]["bootstrap"], C["statistics"]["seed"]
    out = run_dir() / "REPORT_ADDENDUM.md"
    md = ["# REPORT ADDENDUM to Gates 1 and 2 (pre-registered 2026-12-01 11:40 CET; descriptive, no decision)", "",
          f"written {now()} on the Mac from {run_dir()}", "",
          "First post-treatment examination; arm A = mean probability over its seeds; Gate 0 out-of-fold predictions for "
          f"the radiomics ({RAD}) and volumetric ({VOL}) models; paired patient-level bootstrap ({B} resamples, "
          "stratified by IDH) 95% CIs; DeLong p-values. The Gate 1 and Gate 2 decisions are in REPORT_GATE1.md and "
          "REPORT_GATE2.md and do not depend on this report.", ""]
    W = E.variant_preds("armA")
    if W is None:
        n, t = E.job_status("armA", "true", E.all_folds(), E.seeds_of("armA"))
        out.write_text("\n".join(md + [f"Arm A not finished ({n} of {t} runs): nothing computed yet.", ""]))
        print(f"arm A not finished ({n}/{t})")
        return
    O = inputs.gate0_oof().set_index("patient_id")
    F, _ = E.first_last(W)
    pids = F.patient_id.tolist()
    y = E.true_y(pids)
    idx = S.boot_idx(y, B, seed)
    P = {"arm A": F.p.to_numpy(), RAD: O.loc[pids, RAD].to_numpy(), VOL: O.loc[pids, VOL].to_numpy()}

    def diff_row(lbl, ys, pa, pb, ix):
        return f"| {lbl} | {fci(S.auc_diff_ci(ys, pa, pb, ix))} | {fmt(S.delong(ys, pa, pb), 4)} |"

    md += [f"## 1-2. AUROCs and paired differences ({len(pids)} patients, {int(y.sum())} IDH-mutant)", "",
           "| model | AUROC (95% CI) |", "|---|---|"] + [f"| {k} | {fci(S.auc_ci(y, v, idx))} |" for k, v in P.items()]
    md += ["", "| difference | AUROC difference (95% CI) | DeLong p |", "|---|---|---|",
           diff_row(f"arm A minus {RAD}", y, P["arm A"], P[RAD], idx),
           diff_row(f"arm A minus {VOL}", y, P["arm A"], P[VOL], idx),
           diff_row(f"{VOL} minus {RAD}", y, P[VOL], P[RAD], idx), ""]

    st = pd.read_parquet(a.strata)[["scan_id", "since_surgery_days"]]
    dev = inputs.scans()
    first = dev[dev.visit == 1][["patient_id", "scan_id"]].merge(st, on="scan_id", how="left")
    med = float(np.nanmedian(first.since_surgery_days))
    days = first.set_index("patient_id").since_surgery_days
    d = days.loc[pids].to_numpy()
    md += [f"## 3. Time-since-surgery strata (median of the development patients' first examinations: {med:.1f} days; "
           f"Gate 0: 730)", "", "| stratum | n (IDH-mutant) | arm A | radiomics+age | volumetric+age | arm A minus "
           "radiomics+age (DeLong p) | arm A minus volumetric+age (DeLong p) |", "|---|---|---|---|---|---|---|"]
    strata = ((f"<= median ({med:.0f} d)", d <= med), (f"> median ({med:.0f} d)", d > med))
    for lbl, m in strata:
        ys = y[m]
        if len(set(ys)) < 2:
            md.append(f"| {lbl} | {int(m.sum())} ({int(ys.sum())}) | n/a (one class) | | | | |")
            continue
        ix = S.boot_idx(ys, B, seed)
        pa, pr, pv = P["arm A"][m], P[RAD][m], P[VOL][m]
        md.append(f"| {lbl} | {int(m.sum())} ({int(ys.sum())}) | {fci(S.auc_ci(ys, pa, ix))} | {fci(S.auc_ci(ys, pr, ix))} | "
                  f"{fci(S.auc_ci(ys, pv, ix))} | {fci(S.auc_diff_ci(ys, pa, pr, ix))} ({fmt(S.delong(ys, pa, pr), 4)}) | "
                  f"{fci(S.auc_diff_ci(ys, pa, pv, ix))} ({fmt(S.delong(ys, pa, pv), 4)}) |")
    if np.isnan(d).any():
        md.append(f"\n{int(np.isnan(d).sum())} patients without time since surgery (in no stratum).")
    md += ["", "### Gate 2 measure by stratum: ICC(2,1) between the two post-treatment examinations (95% CI)", "",
           "| arm | " + " | ".join(l for l, _ in strata) + " |", "|---|---|---|"]
    for v in ("armA", "armB", "armC"):
        Wv = W if v == "armA" else E.variant_preds(v)
        if Wv is None:
            n, t = E.job_status(v, "true", E.all_folds(), E.seeds_of(v))
            md.append(f"| {v} | pending ({n} of {t} runs) | |")
            continue
        p2, b1, b2, _ = E.agreement_table(v, Wv)
        y2, d2 = E.true_y(p2), days.loc[p2].to_numpy()
        cells = []
        for _, mfun in ((None, lambda x: x <= med), (None, lambda x: x > med)):
            m = mfun(d2)
            if m.sum() < 3 or len(set(y2[m])) < 2:
                cells.append("n/a")
                continue
            ix = S.boot_idx(y2[m], B, seed)
            c1, c2 = b1[m], b2[m]
            cells.append(fci(S.ci([S.icc21(c1[i], c2[i]) for i in ix], S.icc21(c1, c2))))
        md.append(f"| {v} | " + " | ".join(cells) + " |")
    md += ["", "Time since surgery: Gate 0 strata table (clinical, only for strata; never a model input).", ""]
    out.write_text("\n".join(md))
    print(f"written {out}")


if __name__ == "__main__":
    main()
