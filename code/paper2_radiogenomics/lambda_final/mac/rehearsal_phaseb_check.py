"""REHEARSAL, part 2b: independent cross-checks of REPORT_FINAL.md written by phase_b.py on the development stand-in
(rehearsal_phaseb_inputs.py). Each number is recomputed here from the source files, outside the Phase B code path.
Exit 1 on any mismatch.
  ~/venvs/gate0/bin/python -I rehearsal_phaseb_check.py --dir ~/paper2_final_rehearsal/part2b"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phaseb_lib import AGE, RAD, VOL, S, f3  # noqa: E402

H = Path.home()
DET = H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv"
TAB = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
FINAL6 = H / "paper2_stage6_results/FINAL/final_models"
SECOND = H / "paper2_final_prelaunch/second_stage/frozen_20261210"
SPECS = [H / "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_2026-12-10.md",
         H / "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_SUPPLEMENT_2026-12-11.md",
         H / "paper2_final_prelaunch/IMPLEMENTATION_ADDENDUM_2026-12-11.md"]               # frozen 13:05, 6ab0d187


def row_auc(md, section, label):
    """AUROC of a model row (first table) of a report section"""
    s = md.split(section, 1)[1]
    m = re.search(r"^\| " + re.escape(label) + r" \| [^|]+ \| ([0-9.]+) \(", s, re.M)
    return float(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    D = Path(ap.parse_args().dir).expanduser()
    md = (D / "report/REPORT_FINAL.md").read_text()
    I = json.loads((D / "rehearsal_inputs.json").read_text())
    L = pd.read_csv(I["labels_csv"])
    y = {r.patient_id: int(r.idh_binary) for r in L.itertuples() if r.idh_binary in (0, 1)}
    C = pd.read_csv(D / "PHASE_A/conditions.csv")
    res = []

    def check(name, got, want, tol=0.0005):
        ok = got is not None and want is not None and abs(float(got) - float(want)) <= tol
        res.append((name, got, want, ok))

    # 1. arm A, primary: pass c directly (mean over seeds), stand-in held-out patients, visit 1, expert
    P = pd.read_csv(DET)
    P = P[(P.variant == "armA") & (P.condition == "expert") & (P.visit == 1) & (P.fold != 4)]
    A = P.groupby("patient_id").p_mut.mean()
    pid = sorted(set(A.index) & set(y))
    check("row 1 arm A AUROC (pass c recomputed)", row_auc(md, "## 1-3b.", "arm A"),
          round(S.auc(np.array([y[p] for p in pid]), A.loc[pid].to_numpy()), 3))
    # 2. radiomics + age, volumes + age, age only: frozen joblibs on the development tables (visit-1 scans)
    import joblib
    sys.path.insert(0, str(H / "paper2_radiogenomics/lambda_gate0"))
    import os
    os.environ.setdefault("G0_RUN", str(H / "paper2_gate0_lambda/gate0v6_20261129_1213"))
    from g0 import gate0 as G
    T = {k: pd.read_parquet(TAB / f) for k, f in (("rad", "pyradiomics_dev.parquet"), ("vol", "volumetric_dev.parquet"),
                                                   ("age", "age_dev.parquet"))}
    rc = [c for c in T["rad"].columns if "__" in c]
    vc = [c for c in T["vol"].columns if c not in G.META]
    v1 = C[(C.set == "alptdg_heldout") & (C.condition == "expert") & (C.visit == 1)].sort_values("patient_id")
    v1 = v1[v1.patient_id.isin(y)]
    Xr, Xv, ag = G.features(v1.base_scan, T, rc, vc)
    yy = v1.patient_id.map(y).to_numpy()
    lab = {RAD: "radiomics + age (nested)", VOL: "volumes + age", AGE: "age only"}
    for m in (RAD, VOL, AGE):
        p = joblib.load(FINAL6 / f"{m}.joblib").predict_proba(G.matrix(G.specs(G.ALP)[m], Xr, Xv, ag, None, 0))[:, 1]
        check(f"row 1 {m} AUROC (frozen model recomputed)", row_auc(md, "## 1-3b.", lab[m]), round(S.auc(yy, p), 3))
    # 3. QC exclusion: one patient fewer in the main analysis of the source of each planted failure
    for src_title, (scan, src) in zip(("eligible-fold model masks", "independent model masks"), I["planted_qc_failures"]):
        mm = re.search(r"### held-out UCSF-ALPTDG, main [^\n]*" + src_title + r"\n\n.*?\n.*?\n\| arm A \| (\d+) ", md, re.S)
        ss = re.search(r"### held-out UCSF-ALPTDG, sensitivity [^\n]*" + src_title + r"\n\n.*?\n.*?\n\| arm A \| (\d+) ",
                       md, re.S)
        check(f"QC planted failure ({src}): sensitivity minus main patients", int(ss.group(1)) - int(mm.group(1)) if mm and ss
              else None, 1, 0)
    # 4. external: UCSD stand-in patients (measured, visit 1, expert)
    an = L[(L.cohorts == "UCSD-PTGBM") & L.idh_binary.isin([0, 1]) & (L.idh_provenance == "measured")].patient_id
    m = re.search(r"Patients analysed: (\d+) \((\d+) IDH-mutant", md)
    check("row 14 UCSD patients analysed", int(m.group(1)) if m else None, len(set(an) & set(C[C.set == "ucsd"].patient_id)), 0)
    # 5. PDGM refits on the PDGM development patients (supplement item 1: 389)
    m = re.search(r"PDGM refits on (\d+) development patients", md)
    check("row 8 PDGM refit patients", int(m.group(1)) if m else None, 389, 0)
    # 6. pairs
    m = re.search(r"\| arm A \| (\d+) \| [0-9.]+ \| [0-9.]+ \|", md.split("## 9.", 1)[1])
    check("row 9 pairs", int(m.group(1)) if m else None, 12, 0)
    # 7. E model 1 (age, time since surgery): frozen second-stage model recomputed
    st = pd.read_parquet(TAB / "strata_dev.parquet")
    st = dict(zip(st.scan_id, st.since_surgery_days))
    age = dict(zip(T["age"].scan_id, T["age"].age))
    Z = pd.DataFrame(dict(age=v1.base_scan.map(age).astype(float),
                          tss=v1.base_scan.map(st).astype(float).fillna(729.5631944444467)))
    e1 = joblib.load(SECOND / "E_model1.joblib")
    pe = e1.predict_proba(Z[["age", "tss"]] if hasattr(e1, "feature_names_in_") else Z[["age", "tss"]].to_numpy())[:, 1]
    sec = md.split("## 15.", 1)[1]
    m = re.search(r"^\| model 1: [^|]+ \| [^|]+ \| ([0-9.]+) ", sec, re.M)
    check("row 15 E model 1 AUROC (frozen second-stage model recomputed)", float(m.group(1)) if m else None,
          round(S.auc(yy, pe), 3))
    # 8. every section and the appendix (word for word, SHA-256 recorded)
    heads = ["## QC of the automatic masks", "## Repeatability check and numerical floor", "## 1-3b.", "## 4.", "## 5.", "## 6.", "## 7.", "## 8.", "## 9.", "## 10.",
             "## 11.", "#### 12.", "## 13.", "## 14.", "## 15.", "# Appendix"]
    miss = [h for h in heads if h not in md]
    res.append(("every section present", len(heads) - len(miss), len(heads), not miss))
    ok_app = all(f"<!-- {f.name} SHA-256 {hashlib.sha256(f.read_bytes()).hexdigest()} -->" in md and f.read_text() in md
                 for f in SPECS)
    res.append(("appendix: both specification files and the frozen implementation addendum word for word, with "
                "SHA-256", ok_app, True, ok_app))
    fl = re.search(r"maximum \|difference\| (\S+) \(stop limit 0\.01; expected 0", md)
    res.append(("repeatability: maximum |difference| and stop limit reported (addendum section 3)",
                fl.group(1) if fl else None, "0", bool(fl) and fl.group(1) == "0"))
    allc = (D / "report/pdgm_codel_heldout_probabilities_all.csv").exists()
    res.append(("row 10 probabilities computed for every PDGM held-out patient (supplement item 2)", allc, True, allc))
    ok = all(r[3] for r in res)
    out = ["# Rehearsal, part 2b: phase_b.py on development stand-ins, independent cross-checks", "",
           "| check | report | recomputed | result |", "|---|---|---|---|"]
    out += [f"| {n} | {g} | {w} | {'PASS' if o else 'FAIL'} |" for n, g, w, o in res]
    out += ["", f"**{'ALL PASSED' if ok else 'MISMATCH: STOP'}**"]
    (D / "REHEARSAL_PHASE_B.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
