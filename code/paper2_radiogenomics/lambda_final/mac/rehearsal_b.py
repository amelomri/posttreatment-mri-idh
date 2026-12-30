"""REHEARSAL, part 1 (Mac, development data only): the Phase B functions (phaseb_lib.py) must reproduce the frozen
development values before the code is frozen. Any mismatch: exit 1 (stop).
  arm A 0.895 (deterministic pass c, expert masks, visit 1, mean over seeds, 189 patients)
  radiomics + age 0.876, volumes + age 0.914, age only 0.764 (Gate 0 pooled out-of-fold, 189 patients)
  section C: every cell of REPORT_AMEND_DEV.md section C (both mask sources; same inputs as analyse_amend.sh)
  E: 0.788 -> 0.872 (and the secondary 0.881), cross-fitted as fit_second_stage.py
  row 10 code of phase_b.py on UCSF-ALPTDG with the Gate 0 seed: Gate 0 REPORT_2 1p/19q (0.795 / 0.748 with CIs)
  ~/venvs/gate0/bin/python -I rehearsal_b.py --out <folder>"""
import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phaseb_lib import RAD, VOL, AGE, S, section_C, f3  # noqa: E402

H = Path.home()
DET = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf"
DETI = H / "paper2_amend_results/amendindep_20261205_1503/run/jobs/post__detinf"
RADP = [H / "paper2_stage6_results/FINAL/rq3_radiomics_predictions.csv",
        H / "paper2_amend_results/FINAL/rq3_radiomics_predictions_indep.csv"]
REPORT = H / "paper2_amend_results/FINAL/REPORT_AMEND_DEV.md"
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
LAB = H / "paper2_amend_bundle/inputs/labels_dev.csv"
EXPECT = {"armA": 0.895, RAD: 0.876, VOL: 0.914, AGE: 0.764, "E_model1": 0.788, "E_model2_primary": 0.872,
          "E_secondary_armA": 0.881}


def load():
    D = pd.read_csv(DET / "detinf_predictions.csv")
    DI = pd.read_csv(DETI / "detinf_predictions.csv")
    DI = DI[DI.condition.str.startswith("indep") | (DI.condition == "expert")]
    DI = DI.assign(condition=DI.condition.replace({"expert": "expert_indep_pass"}))
    D = pd.concat([D[~D.condition.str.startswith("indep")], DI])
    D = D.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()
    D = D.rename(columns={"variant": "model", "p_mut": "p"})
    R = pd.concat([pd.read_csv(f) for f in RADP])
    R = R.rename(columns={"scan_id": "base_scan", "p_mut": "p"})[D.columns.tolist()]
    P = pd.concat([D, R], ignore_index=True).drop_duplicates(["model", "base_scan", "condition"])
    L = pd.read_csv(LAB)
    return P, dict(zip(L.patient_id, L.idh_binary))


def thresholds(P, model, y):
    """= amend_analyses.thresholds: per outer fold, Youden on the pooled visit-1 expert predictions of the other folds"""
    X = P[(P.model == model) & (P.condition == "expert") & (P.visit == 1)]
    if model in (RAD, VOL) and X.patient_id.nunique() < 150:
        O = pd.read_parquet(G0 / "gate0_TRUE/oof_UCSF-ALPTDG.parquet")
        X = O.assign(p=O[model])[["patient_id", "fold", "p"]]
    return {k: S.youden(X[X.fold != k].patient_id.map(y), X[X.fold != k].p) for k in range(5)}


def cells(lines):
    """section C model rows -> {(source, model): [cells 1..9]}"""
    out, src = {}, None
    for ln in lines:
        if ln.startswith("### "):
            src = "auto" if ("eligible" in ln) else "indep"
        m = re.match(r"^\| ([^|]+) \| (\d+ \(\d+\)) \|(.*)$", ln)
        if m and src:
            c = [x.strip() for x in ln.strip().strip("|").split("|")]
            out[(src, c[0])] = c[1:10]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    P, y = load()
    res, ok = [], True
    # 1. arm A
    X = P[(P.model == "armA") & (P.condition == "expert") & (P.visit == 1)]
    a = S.auc(X.patient_id.map(y), X.p)
    res.append(("arm A AUROC (189, pass c)", len(X), a, EXPECT["armA"]))
    # 2. Gate 0
    O = pd.read_parquet(G0 / "gate0_TRUE/oof_UCSF-ALPTDG.parquet")
    for m in (RAD, VOL, AGE):
        res.append((f"{m} AUROC (Gate 0 out of fold)", len(O), S.auc(O.patient_id.map(y), O[m]), EXPECT[m]))
    # 3. section C
    lab = {"armA": "armA", RAD: RAD, VOL: VOL, "armC": "armC", "robust": "robust"}
    thr = {m: thresholds(P, m, y) for m in lab}
    md, _ = section_C(P, y, thr, ["auto", "indep"], list(lab), "development", min_patients=10)
    mine = cells(md)
    from phaseb_lib import LABEL
    inv = {LABEL[k]: k for k in lab}
    mine = {(s, inv.get(m, m)): v for (s, m), v in mine.items()}
    ref_lines = REPORT.read_text().split("## C.")[1].split("\n## ")[0].splitlines()
    ref = cells(ref_lines)
    nC, badC = 0, []
    for k, v in ref.items():
        nC += 1
        if mine.get(k) != v:
            badC.append((k, v, mine.get(k)))
    (out / "section_C_rehearsal.md").write_text("\n".join(md))
    # 4. E (cross-fitted, as fit_second_stage.py)
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    Q = pd.read_csv(DET / "detinf_predictions.csv")
    Q = Q[(Q.condition == "expert") & (Q.visit == 1) & Q.variant.isin(["imaging_only", "armA"])]
    Q = Q.groupby(["variant", "base_scan", "patient_id", "fold"]).p_mut.mean().reset_index()
    W = Q.pivot_table(index=["base_scan", "patient_id", "fold"], columns="variant", values="p_mut").reset_index()
    T = pd.read_parquet(G0 / "tables/strata_dev.parquet")[["scan_id", "since_surgery_days"]]
    A = pd.read_parquet(G0 / "tables/age_dev.parquet")[["scan_id", "age"]]
    W = W.merge(T, left_on="base_scan", right_on="scan_id").drop(columns="scan_id").merge(
        A, left_on="base_scan", right_on="scan_id").drop(columns="scan_id").sort_values("patient_id").reset_index(drop=True)
    yy = W.patient_id.map(y).to_numpy().astype(int)
    feats = {"E_model1": ["age", "tss"], "E_model2_primary": ["age", "tss", "imaging_only"],
             "E_secondary_armA": ["age", "tss", "armA"]}
    cf = {k: np.full(len(W), np.nan) for k in feats}
    for k in range(5):
        tr, te = (W.fold != k).to_numpy(), (W.fold == k).to_numpy()
        Z = W.assign(tss=W.since_surgery_days.fillna(W.loc[tr, "since_surgery_days"].median()))
        for m, cols in feats.items():
            cf[m][te] = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)).fit(
                Z.loc[tr, cols], yy[tr]).predict_proba(Z.loc[te, cols])[:, 1]
    for m in feats:
        res.append((f"E {m} (cross-fitted)", len(W), S.auc(yy, cf[m]), EXPECT[m]))
    # 5. the row 10 code of phase_b.py (codel_oof) on UCSF-ALPTDG with the Gate 0 seed = Gate 0 REPORT_2, exploratory
    #    1p/19q, all labels: age only 0.795 (0.702-0.881), radiomics + age 0.748 (0.646-0.841), n 97
    import os
    os.environ.setdefault("G0_RUN", str(G0.parent))
    import phase_b as PB
    G = PB.g0()
    T, fold_of, _, _, _ = G.load(PB.TABLES, PB.SPLIT)
    DA = G.cohort_data(G.ALP, T, fold_of)
    _, yc, _, CE = PB.codel_oof(G, T, fold_of, DA, G.ALP, G.G["seed"])
    want = {"age_only": "97 0.795 (0.702 to 0.881)", RAD: "97 0.748 (0.646 to 0.841)"}
    codel_got = {r.model: f"{r.n} {f3(r.auc)} ({f3(r.ci_low)} to {f3(r.ci_high)})" for r in CE.itertuples()}
    codel_ok = all(codel_got.get(m) == w for m, w in want.items())
    ok &= codel_ok
    lines = ["# Rehearsal, part 1: development values reproduced by the Phase B functions", "",
             "| quantity | n | got | expected (frozen) | result |", "|---|---|---|---|---|"]
    for nm, n, got, exp in res:
        r = round(got, 3) == exp
        ok &= r
        lines.append(f"| {nm} | {n} | {f3(got, 4)} | {exp:.3f} | {'PASS' if r else 'FAIL'} |")
    okC = not badC and nC > 0
    ok &= okC
    lines += ["", f"Section C (REPORT_AMEND_DEV.md): {nC} model rows x 9 cells compared; mismatches: {len(badC)} -> "
                  f"{'PASS' if okC else 'FAIL'}"]
    for k, v, w in badC[:20]:
        lines += [f"- {k}: frozen {v}", f"  got {w}"]
    lines += ["", "Row 10 code of phase_b.py (codel_oof) on UCSF-ALPTDG, Gate 0 seed, vs Gate 0 REPORT_2 (exploratory "
                  "1p/19q, all labels):"]
    lines += [f"- {m}: got {codel_got.get(m)}; Gate 0 {w}" for m, w in want.items()]
    lines += [f"-> {'PASS' if codel_ok else 'FAIL'}"]
    lines += ["", f"**{'ALL PASSED' if ok else 'MISMATCH: STOP'}**"]
    (out / "REHEARSAL_B_DEV.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
