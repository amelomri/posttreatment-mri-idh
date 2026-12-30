"""Part 2 (post hoc treatment strata, requested 20 Dec 2026): descriptive table of IDH AUROC within the three treatment
strata, exactly as written in RULES.md (SHA-256 recorded in RULES.md.sha256 before this script was run).

Specified in the protocol but not run before unblinding; analysed post hoc after unblinding, descriptive only.
No significance tests, no p-values, no between-model differences, no model fitting, no new inference: frozen
predictions only. Reads only; writes only into this folder (table.csv, table.md; the console output is saved as
run.log). Prints no patient identifier.

  cd <this folder> && PYTHONDONTWRITEBYTECODE=1 ~/venvs/gate0/bin/python -I -B part2_table.py | tee run.log"""
import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
OUT = Path(__file__).resolve().parent
KIT = H / "paper2_radiogenomics"
for p in (KIT / "lambda_final/mac", KIT / "lambda_amend"):
    sys.path.insert(0, str(p))

G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
RR = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
F = dict(
    rules=OUT / "RULES.md",
    phase_b=KIT / "lambda_final/mac/phase_b.py",
    phaseb_lib=KIT / "lambda_final/mac/phaseb_lib.py",
    amend_lock=H / "paper2_amend_bundle/inputs/amend_lock.json",
    detinf=H / "paper2_amend_results/amend_20261204_1440/run/jobs/post__detinf/detinf_predictions.csv",
    oof=H / "paper2_amend_bundle/inputs/gate0_oof_alptdg.csv",
    labels_dev=H / "paper2_amend_bundle/inputs/labels_dev.csv",
    pyrad_dev=G0 / "tables/pyradiomics_dev.parquet",
    strata_dev=G0 / "tables/strata_dev.parquet",
    strata_ho=G0 / "tables/LOCKED_heldout_strata.parquet",
    patients=G0 / "split/v2/patients.csv",
    preds=RR / "predictions_all_conditions.csv",
    primary=RR / "primary.csv",
    report=RR / "REPORT_FINAL.md",
    ucsd_lab=H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv",
    ucsd_xlsx=KIT / "data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx",
)
EXPECTED = dict(   # source of each value: RULES.md, Part 0 log, code freeze 20261219_0331, Gate 0 outputs/SHA256SUMS
    phase_b="ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954",
    phaseb_lib="6c726fc9696b076074fbad612be499d17e943ad9217d55be876a0c534c07dea5",
    amend_lock="507f14b80bde9dae498fde6262daa290d9933d2545ecbac60aacc08d99cf5cba",
    detinf="600514f52cec877edc94d12d5c88841457290f17da8457f0f3343e5202dcb0a3",
    oof="c15fb63f90ef3fb7ce690542efc5ffe12fe697c2b07ef618c97cdcba5b418db4",
    labels_dev="6d7fd83858074a051fae200eb01e4c8b2fbbb3a4dd2e7006ced9799fefa372cb",
    pyrad_dev="f36a8c5ee7c1b34135ae7f7f508ddcf83332c550df710a7bf239fe66fea05606",
    strata_dev="b302820d0531104cfdad2e3e8f57d4866fb0344c050ecde19c5465f26324ec5a",
    strata_ho="ca8c5edaf6cbfa6637d8ec09aeae63298bedecc7fbc3e37078cee20c2eec5a44",
    patients="31105c4300398b86169c3e0419694ee4f165d8a3a24fd09a25873d0c0fb525ff",
    preds="d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e",
    primary="fffc20c8f0154325b355b9fd58803935b11d915620be4d0f66743928e4a35e65",
    report="2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d",
    ucsd_lab="3ea1a64af9e05e364011b9558542257ec30a73e498f125a5497b43a39a75b51c",
    ucsd_xlsx="bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d",
)
AMEND_CODE = "085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488"   # amend_lock.json code_sha256
HEADER = ("Specified in the protocol but not run before unblinding; analysed post hoc after unblinding, descriptive "
          "only. No significance tests.")
MIN_CLASS = 10
NOT_EST = "not estimated (too few patients)"
RT_COL = "Days from Acquistion to Date of first radiation"          # [sic], data_checks.py line 196
CH_COL = "Days from Acquisition to Date of 1st chemo start"          # data_checks.py line 197


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stop(msg):
    print(f"STOP: {msg}")
    sys.exit(1)


# ------------------------------------------------------------------------------------------------ 0. checks
for f in ("table.csv", "table.md"):
    if (OUT / f).exists():
        stop(f"{f} already exists: this script writes its outputs once only")
rec = (OUT / "RULES.md.sha256").read_text().split()[0]
if sha(F["rules"]) != rec:
    stop("RULES.md differs from the SHA-256 recorded before the run")
print(f"RULES.md SHA-256 {rec}: matches RULES.md.sha256")
bad = 0
for k, v in EXPECTED.items():
    got = sha(F[k])
    ok = got == v
    bad += not ok
    print(f"{'MATCH   ' if ok else 'MISMATCH'} {k:11s} {got}")
from g12.common import code_sha256  # noqa: E402  (frozen amendment code: g12/stats.py, clinical.py, data_checks.py)
amend = code_sha256()
print(f"{'MATCH   ' if amend == AMEND_CODE else 'MISMATCH'} amendment code (g12, src/radiogenomics) {amend}")
bad += amend != AMEND_CODE
if bad:
    stop(f"{bad} input(s) differ from the frozen SHA-256")

from phaseb_lib import AGE, B, RAD, SEED, VOL, S, fci  # noqa: E402  (frozen; S = g12.stats)
import phase_b  # noqa: E402  (frozen; only analysed_ucsd is used)

MODELS = ["armA", RAD, VOL, AGE]
MLAB = {"armA": "arm A", RAD: "radiomics + age (nested)", VOL: "volumes + age", AGE: "age only"}
assert (B, SEED) == (2000, 2026)

# ------------------------------------------------------------------------------------------------ 1. development
L = pd.read_csv(F["labels_dev"], usecols=["patient_id", "idh_binary"])
ydev = {r.patient_id: int(r.idh_binary) for r in L.itertuples() if r.idh_binary in (0, 1)}
D = pd.read_csv(F["detinf"], usecols=["variant", "base_scan", "condition", "patient_id", "visit", "fold", "p_mut"])
D = D.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()  # seeds
A = D[(D.variant == "armA") & (D.condition == "expert") & (D.visit == 1)]
if A.patient_id.duplicated().any():
    stop("development arm A: more than one visit-1 expert examination for a patient")
A = A.set_index("patient_id")
O = pd.read_csv(F["oof"], usecols=["patient_id", RAD, VOL, AGE, "y_used"]).set_index("patient_id")
FE = pd.read_parquet(F["pyrad_dev"], columns=["patient_id", "scan_id", "cohort", "first_exam"])
FE = FE[(FE.cohort == "UCSF-ALPTDG") & FE.first_exam]
if FE.patient_id.duplicated().any():
    stop("development: more than one Gate 0 first examination for a patient")
exam_dev = dict(zip(FE.patient_id, FE.scan_id))
pid_dev = sorted(p for p in ydev if p in A.index and p in O.index)
if len(pid_dev) != 189:
    stop(f"development: {len(pid_dev)} analysed patients, expected 189")
mism = sum(exam_dev.get(p) != A.loc[p, "base_scan"] for p in pid_dev)
if mism:
    stop(f"development: {mism} patients whose Gate 0 first examination differs from arm A's visit-1 examination")
if any(int(O.loc[p, "y_used"]) != ydev[p] for p in pid_dev):
    stop("development: gate0_oof y_used differs from labels_dev idh_binary")
print(f"development: {len(pid_dev)} analysed; Gate 0 first examination = arm A visit-1 examination for all; "
      f"y_used = idh_binary for all")
Pdev = pd.DataFrame({"armA": A.loc[pid_dev, "p_mut"].to_numpy()}, index=pid_dev)
for m in (RAD, VOL, AGE):
    Pdev[m] = O.loc[pid_dev, m].to_numpy()

# ------------------------------------------------------------------------------------------------ 2. held-out, UCSD
P = pd.read_csv(F["preds"], usecols=["model", "set", "condition", "visit", "patient_id", "base_scan", "p"])
pat = pd.read_csv(F["patients"], usecols=["patient_id", "split", "idh"])          # columns by name only
pat = pat[pat.split == "heldout"]
yho = {r.patient_id: (1 if r.idh == "mutant" else 0) for r in pat.itertuples() if r.idh in ("mutant", "wildtype")}
X = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)]
Who = X.pivot_table(index="patient_id", columns="model", values="p")
exam_ho = X.drop_duplicates("patient_id").set_index("patient_id").base_scan
pid_ho = sorted(set(X.patient_id) & set(yho))
if len(pid_ho) != 46:
    stop(f"held-out: {len(pid_ho)} analysed patients, expected 46")

U = pd.read_csv(F["ucsd_lab"], usecols=["patient_id", "idh", "idh_src"])
U = U.rename(columns={"idh_src": "idh_provenance"}).assign(cohorts="UCSD-PTGBM")
U["idh_binary"] = np.where(U.idh == "mutant", 1, np.where(U.idh == "wildtype", 0, -1))
an = phase_b.analysed_ucsd(U)                                                      # frozen analysed set (row 14)
yu = {r.patient_id: int(r.idh_binary) for r in U.itertuples() if r.patient_id in an}
XU = P[(P.set == "ucsd") & (P.condition == "expert")]
if XU.drop_duplicates(["patient_id", "base_scan"]).patient_id.duplicated().any():
    stop("UCSD: more than one expert examination for a patient")
Wu = XU.pivot_table(index="patient_id", columns="model", values="p")
exam_u = XU.drop_duplicates("patient_id").set_index("patient_id").base_scan
pid_u = sorted(set(XU.patient_id) & an)
if len(pid_u) != 122:
    stop(f"UCSD: {len(pid_u)} analysed patients, expected 122")
print(f"held-out: {len(pid_ho)} analysed of {X.patient_id.nunique()} with a visit-1 expert examination; "
      f"UCSD: {len(pid_u)} analysed of {XU.patient_id.nunique()}")

# ------------------------------------------------------------------------------------------------ 3. strata values
TX = {"c": "chemo", "rt": "RT", "n": "none"}


def alp_levels(strata_file, exam):
    T = pd.read_parquet(strata_file, columns=["scan_id", "rt_before", "chemo_before", "on_treatment"]).set_index("scan_id")
    if T.index.duplicated().any():
        stop(f"duplicated scan_id in {Path(strata_file).name}")
    miss =[p for p, s in exam.items() if s not in T.index]
    if miss:
        stop(f"{len(miss)} examinations not in {Path(strata_file).name}")
    lv = lambda v: "missing" if v == "unknown" else v  # noqa: E731
    return {p: {"rt": lv(T.loc[s, "rt_before"]), "chemo": lv(T.loc[s, "chemo_before"]),
                "tx": TX.get(T.loc[s, "on_treatment"], "missing")} for p, s in exam.items()}


xl = pd.read_excel(F["ucsd_xlsx"], sheet_name="Cinical info")
xl.columns = [str(c).strip() for c in xl.columns]
if xl.ID.duplicated().any():
    stop("UCSD clinical table: duplicated ID")
xl = xl.set_index("ID")


def r1(v):                                   # data_checks.py lines 196-200: < 0 yes, otherwise no, not a number missing
    x = pd.to_numeric(pd.Series([v]), errors="coerce").iloc[0]
    return "missing" if pd.isna(x) else ("yes" if x < 0 else "no")


miss = [p for p, s in exam_u.items() if s not in xl.index]
if miss:
    stop(f"UCSD: {len(miss)} examinations not in the clinical table")
lev = {"Development": alp_levels(F["strata_dev"], {p: exam_dev[p] for p in exam_dev}),
       "Held-out UCSF-ALPTDG": alp_levels(F["strata_ho"], exam_ho.to_dict()),
       "External UCSD-PTGBM": {p: {"rt": r1(xl.loc[s, RT_COL]), "chemo": r1(xl.loc[s, CH_COL])}
                               for p, s in exam_u.items()}}
# all patients of the cohort with a first examination (analysed + IDH missing)
allp = {"Development": sorted(exam_dev), "Held-out UCSF-ALPTDG": sorted(exam_ho.index),
        "External UCSD-PTGBM": sorted(exam_u.index)}
analysed = {"Development": (pid_dev, ydev, Pdev),
            "Held-out UCSF-ALPTDG": (pid_ho, yho, Who),
            "External UCSD-PTGBM": (pid_u, yu, Wu)}

# ------------------------------------------------------------------------------------------------ 4. cross-check
print("\ncross-check, all analysed patients of each cohort (not a stratum; not in the table):")
prim = pd.read_csv(F["primary"]).set_index("model")
rep = F["report"].read_text()
for c, (pid, y, W) in analysed.items():
    yy = np.array([y[p] for p in pid])
    idx = S.boot_idx(yy, B, SEED)
    for m in MODELS:
        a = S.auc_ci(yy, W.loc[pid, m].to_numpy(float), idx)
        note = ""
        if c == "Held-out UCSF-ALPTDG":
            same = np.allclose(a, prim.loc[m, ["auc", "lo", "hi"]].to_numpy(float), rtol=0, atol=1e-12)
            note = "= primary.csv" if same else "DIFFERS from primary.csv"
            if not same:
                stop(f"held-out {m}: AUROC differs from the frozen primary.csv")
        elif c == "External UCSD-PTGBM":
            note = "string found in REPORT_FINAL" if fci(a) in rep else "string NOT found in REPORT_FINAL"
        print(f"  {c:22s} {MLAB[m]:26s} n {len(pid)} ({int(yy.sum())} mut / {int((yy == 0).sum())} wt) "
              f"AUROC {fci(a)}  {note}")

# ------------------------------------------------------------------------------------------------ 5. table
VARS = [("rt", "Radiotherapy before the scan", ["yes", "no", "missing"]),
        ("chemo", "Chemotherapy before the scan", ["yes", "no", "missing"]),
        ("tx", "Treatment at the time of the scan", ["chemo", "RT", "none", "missing"])]
rows = []
for c, (pid, y, W) in analysed.items():
    for key, vname, levels in VARS:
        if c == "External UCSD-PTGBM" and key == "tx":
            rows.append(dict(cohort=c, variable=vname, level="not available", status="not available"))
            continue
        tot = 0
        for lvl in levels:
            sp = [p for p in pid if lev[c][p][key] == lvl]
            nm = sum(1 for p in allp[c] if p not in set(pid) and lev[c][p][key] == lvl)
            yy = np.array([y[p] for p in sp], dtype=int)
            r = dict(cohort=c, variable=vname, level=lvl, patients=len(sp), idh_mutant=int(yy.sum()),
                     idh_wildtype=int((yy == 0).sum()), idh_missing=nm)
            tot += len(sp)
            if r["idh_mutant"] >= MIN_CLASS and r["idh_wildtype"] >= MIN_CLASS:
                idx = S.boot_idx(yy, B, SEED)
                r["status"] = "estimated"
                for m in MODELS:
                    a = S.auc_ci(yy, W.loc[sp, m].to_numpy(float), idx)
                    r.update({f"{m}_auroc": a[0], f"{m}_ci_low": a[1], f"{m}_ci_high": a[2]})
            else:
                r["status"] = NOT_EST
            rows.append(r)
        if tot != len(pid):
            stop(f"{c} {vname}: levels add up to {tot}, expected {len(pid)}")
T = pd.DataFrame(rows)
for col in ["patients", "idh_mutant", "idh_wildtype", "idh_missing"]:
    T[col] = T[col].astype("Int64")
T.to_csv(OUT / "table.csv", index=False)


def cell(r, m):
    if r["status"] == "estimated":
        return fci((r[f"{m}_auroc"], r[f"{m}_ci_low"], r[f"{m}_ci_high"]))
    return r["status"]


md = ["# IDH AUROC within the treatment strata (post hoc, descriptive)", "", f"**{HEADER}**", "",
      f"Rules: RULES.md (SHA-256 {rec}), written and hashed before this table was computed. Requested by Amel Omri "
      "after the supervisors' reply of 20 Dec 2026.", "",
      "Unit: patient, first post-treatment examination, expert masks, frozen predictions (development: out of fold). "
      f"AUROC (95% CI): patient-level bootstrap, 2,000 resamples stratified by IDH within the stratum, seed 2026 "
      f"(frozen evaluation code). Shown only when the stratum has at least {MIN_CLASS} IDH-mutant and at least "
      f"{MIN_CLASS} IDH-wildtype patients. \"IDH missing\": patients of the cohort with this level who are not "
      "analysed because their IDH label is missing (UCSD: not measured). No significance tests, no p-values, no "
      "between-model differences.", ""]
for c, (pid, y, W) in analysed.items():
    yy = np.array([y[p] for p in pid])
    md += [f"## {c}: {len(pid)} patients ({int(yy.sum())} IDH-mutant / {int((yy == 0).sum())} IDH-wildtype)", "",
           "| variable | level | patients | IDH-mutant | IDH-wildtype | IDH missing | " +
           " | ".join(MLAB[m] for m in MODELS) + " |", "|---|---|---|---|---|---|" + "---|" * len(MODELS)]
    for r in T[T.cohort == c].to_dict("records"):
        if r["status"] == "not available":
            md.append(f"| {r['variable']} | not available | | | | | " + " | ".join(["not available"] * len(MODELS)) + " |")
            continue
        md.append(f"| {r['variable']} | {r['level']} | {r['patients']} | {r['idh_mutant']} | {r['idh_wildtype']} | "
                  f"{r['idh_missing']} | " + " | ".join(cell(r, m) for m in MODELS) + " |")
    md.append("")
md += ["Variable definitions (RULES.md a): UCSF-ALPTDG, frozen Gate 0 strata tables (clinical.py scan_clinical); "
       "treatment at the time of the scan as coded (chemo / RT / none), no regrouping. UCSD-PTGBM: radiotherapy and "
       "chemotherapy before the scan from the days to first radiation / first chemotherapy start (< 0 yes, >= 0 no, "
       "not a number missing; data_checks.py rule written before unblinding); treatment at the time of the scan not "
       "available in the UCSD table.", ""]
(OUT / "table.md").write_text("\n".join(md))
print("\ntable.csv and table.md written:", len(T), "rows")
