"""POST HOC, read-only (follow-up 5, 30 Dec 2026). C4: which examinations of the two merged UCSF-ALPTDG patients
(held-out PID0693, development PID0795; two identifiers and 4 examinations each) were used. Identifier columns only; no
label, no prediction value, no image is read. The raw identifiers are used in memory only: every output names an
examination E1-E4 (chronological order within the patient, by Gate 0 days since surgery; the values are not written)
and its identifier as "identifier 1" (the one holding E1) or "identifier 2".

Reproduction first (stops on any difference):
  R0 SHA-256 of the inputs (final bundle against SHA256SUMS_inputs, Phase A against PHASE_A/SHA256SUMS, Phase B
     re-run files against the hashes in DECISIONS_LOG.md of 19 Dec 10:05);
  R1 final_scans.csv: 46 held-out UCSF-ALPTDG patients, 92 examinations (visit 1: 46, visit 2: 46), as the frozen
     implementation addendum (DECISIONS_LOG 11 Dec 13:05: "27 of 46 patients eligible, i.e. 54 of 92 examinations");
     Gate 0 scans.parquet: 94 held-out UCSF-ALPTDG examinations (so 2 examinations have no visit);
  R2 REPORT_FINAL.md: primary endpoint 46 patients; RQ2 agreement 46 patients.
Then: chronological order of the 4 examinations of each patient; every row of every final-evaluation file (Phase A,
Phase B, final bundle) that holds a PID0693 examination; every file whose name or text contains either PID0693
identifier (text files of the run, Phase B folders and bundle).
  ~/venvs/gate0/bin/python -I -B c4_merged_patients.py <out_dir>
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common5 as C  # noqa: E402

H = C.H
RUN = H / "paper2_final_results/L2/final_20261218_2210"
PA = RUN / "shared/PHASE_A"
FB = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
FB0 = H / "paper2_final_results/FINAL_final_20261218_2210"
BUN = H / "paper2_final_bundle/inputs"
TAB = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables"
DLOG = C.R / "DECISIONS_LOG.md"
TEXT = {".csv", ".md", ".json", ".tsv", ".txt", ".log"}


def sums(f):
    return {ln.split()[1].lstrip("./").lstrip("*"): ln.split()[0] for ln in Path(f).read_text().splitlines() if ln.strip()}


def exams(pid, strata, cohort="UCSF-ALPTDG"):
    S = pd.read_parquet(TAB / "scans.parquet", columns=["scan_id", "patient_id", "patient_key", "cohort", "first_exam"])
    T = pd.read_parquet(strata, columns=["scan_id", "patient_id", "since_surgery_days"])
    s = S[(S.patient_id == pid) & (S.cohort == cohort)].merge(T[["scan_id", "since_surgery_days"]], on="scan_id", how="left")
    if len(s) != 4 or s.since_surgery_days.isna().any() or s.since_surgery_days.duplicated().any():
        C.stop(f"{pid}: {len(s)} examinations or missing / tied days")
    s = s.sort_values("since_surgery_days").reset_index(drop=True)
    s["exam"] = [f"E{i + 1}" for i in range(4)]
    k1 = s.patient_key.iloc[0]
    s["identifier"] = ["identifier 1" if k == k1 else "identifier 2" for k in s.patient_key]
    s["timepoint"] = s.scan_id.str.extract(r"_time(\d)$")[0]
    return s


def main(out):
    out = Path(out)
    checks = {}
    C.src(Q := C.Q3.REPF, C.FROZEN[C.Q3.REPF])
    C.src(DLOG, "2c0a1583a35395cecb23c34d6bbae8ab18d49b02d26772867f74847a0e707b3e")
    bs = sums(BUN / "SHA256SUMS_inputs")
    for f in ("final_scans.csv", "a0_scans.csv", "ages_final.csv"):
        C.src(BUN / f, bs[f])
    ps = sums(PA / "SHA256SUMS")
    files_pa = sorted(p for p in PA.glob("*.csv"))
    for f in files_pa:
        C.src(f, ps[f.name])
    dl = DLOG.read_text()
    files_fb = sorted(FB.glob("*.csv"))
    for f in files_fb:
        h = C.sha(f)
        if f"{f.name} `{h}`" not in dl:
            C.stop(f"{f.name}: SHA-256 not the one recorded in DECISIONS_LOG.md")
        C.src(f)
    for f in (TAB / "scans.parquet", TAB / "LOCKED_heldout_strata.parquet", TAB / "strata_dev.parquet"):
        C.src(f)
    checks["R0_inputs_sha256"] = "all match (bundle, Phase A, Phase B re-run CSVs as recorded on 19 Dec)"
    F = pd.read_csv(BUN / "final_scans.csv", usecols=["scan_id", "patient_id", "set", "visit"])
    A = F[F.set == "alptdg_heldout"]
    got = (A.patient_id.nunique(), len(A), int((A.visit == 1).sum()), int((A.visit == 2).sum()))
    S = pd.read_parquet(TAB / "scans.parquet", columns=["scan_id", "cohort", "split"])
    n94 = int(((S.cohort == "UCSF-ALPTDG") & (S.split == "heldout")).sum())
    if got != (46, 92, 46, 46) or n94 != 94:
        C.stop(f"R1 {got} / {n94}")
    checks["R1_final_scans_46_patients_92_exams_and_gate0_94"] = f"{got}; Gate 0 held-out UCSF-ALPTDG examinations {n94}"
    rep = Q.read_text()
    if "| arm A | 46 (24 / 22) |" not in rep or "| arm A | 46 | 0.967" not in rep:
        C.stop("R2 REPORT_FINAL primary / RQ2 counts")
    checks["R2_REPORT_FINAL_primary_46_and_RQ2_46"] = True
    # chronological order
    E98 = exams("PID0693", TAB / "LOCKED_heldout_strata.parquet")
    E200 = exams("PID0795", TAB / "strata_dev.parquet")
    order = []
    for pid, E in (("PID0693", E98), ("PID0795", E200)):
        for r in E.itertuples():
            order.append(dict(patient=pid, exam=r.exam, identifier=r.identifier, timepoint=r.timepoint,
                              gate0_first_exam=bool(r.first_exam)))
    pd.DataFrame(order).to_csv(out / "c4_exam_order.csv", index=False)
    lab = dict(zip(E98.scan_id, E98.exam))
    ids = sorted(set(E98.patient_key))
    # rows of PID0693 in every final-evaluation table
    rows = []
    for f in [BUN / "final_scans.csv", BUN / "a0_scans.csv", BUN / "ages_final.csv"] + files_pa + files_fb:
        D = pd.read_csv(f, dtype=str)
        keycols = [c for c in ("base_scan", "scan_id", "first_scan") if c in D.columns]
        ex = pd.Series(pd.NA, index=D.index, dtype=object)
        for c in keycols:      # base examination inside a scan or condition name (e.g. <scan>__<condition>)
            ex = ex.fillna(D[c].str.extract(r"(UCSF-ALPTDG__\d{6}_time\d)(?![0-9])", expand=False).map(lab))
        hit = ex.notna()
        if "patient_id" in D.columns:
            hit |= D.patient_id == "PID0693"
        X = D[hit]
        name = str(f).replace(str(H), "~")
        if X.empty:
            rows.append(dict(file=name, exam="none", rows=0))
            continue
        ex = ex[hit].fillna("PID0693 row without examination name")
        for e, g in X.groupby(ex):
            rows.append(dict(file=name, exam=e, rows=len(g),
                             visits=";".join(sorted(g.visit.dropna().unique())) if "visit" in g else "",
                             conditions=";".join(sorted(g.condition.dropna().unique())) if "condition" in g else "",
                             models=g.model.nunique() if "model" in g else "",
                             mask_sources=";".join(sorted(g.mask_source.dropna().unique())) if "mask_source" in g else ""))
    R = pd.DataFrame(rows)
    R.to_csv(out / "c4_PID0693_rows.csv", index=False)
    # raw search for either PID0693 identifier: file names and text files
    found = []
    for root in (RUN, FB, FB0, BUN):
        for f in root.rglob("*"):
            if not f.is_file():
                continue
            nm = [i for i in ids if i in f.name]
            tx = []
            if f.suffix in TEXT and f.stat().st_size < 200_000_000:
                b = f.read_bytes()
                tx = [i for i in ids if re.search(rb"(?<!\d)" + i.encode() + rb"(?!\d)", b)]
            for i in sorted(set(nm) | set(tx)):
                found.append(dict(file=str(f).replace(str(H), "~").replace(i, "<" + E98[E98.patient_key == i].identifier.iloc[0] + ">"),
                                  identifier=E98[E98.patient_key == i].identifier.iloc[0], in_name=i in nm, in_text=i in tx))
    G = pd.DataFrame(found)
    G.to_csv(out / "c4_identifier_search.csv", index=False)
    summ = dict(identifier_2_files=int((G.identifier == "identifier 2").sum()) if len(G) else 0,
                identifier_1_files=int((G.identifier == "identifier 1").sum()) if len(G) else 0)
    (out / "c4_checks.json").write_text(json.dumps(dict(checks=checks, search=summ, sources=C.SOURCES), indent=1))
    print(json.dumps(checks, indent=1))
    print(pd.DataFrame(order).to_string(index=False))
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 90)
    print(R[R.rows > 0].to_string(index=False))
    print(R[R.rows == 0].file.tolist())
    print(summ)
    if len(G):
        print(G.groupby(["identifier", "in_name", "in_text"]).size())


if __name__ == "__main__":
    main(sys.argv[1])
