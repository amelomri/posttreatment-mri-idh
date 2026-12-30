"""POST HOC sensitivity check (review preparation, 28 Dec 2026), S2: Table S5 (post hoc treatment strata).
Read only. No model fitting, no inference, no significance test. Nothing frozen is changed.

Starts from the frozen post hoc rules and code: paper2_final_results/post_hoc_treatment_strata_20261220/RULES.md
(551751ef...) and part2_table.py (9ed850e2...). part2_table.py refuses to write twice into its own folder, so its
sections 0-5 are repeated here unchanged (same inputs, same SHA-256 checks, same frozen phaseb_lib / g12.stats
functions, same minimum-data rule of 10 IDH-mutant and 10 IDH-wildtype, same bootstrap: 2,000, seed 2026).

  1. Rebuilds table.csv and table.md and stops unless (a) their SHA-256 equal the files as the script wrote them on
     21 Dec (DECISIONS_LOG.md line 1866: 4d7d73cc..., bcd43ebe...) and (b) the frozen files of today differ from them
     only by the footnote added at Amel's request on 21 Dec 09:13 (DECISIONS_LOG.md lines 1867-1871).
  2. Rebuilds rt_before / chemo_before from the split manifest with the frozen function scan_clinical (no label column
     is read) and checks them against the Gate 0 strata tables. Finds by rule the analysed visit-1 examinations whose
     radiotherapy or chemotherapy value is a date serial (absolute value above 36,500 days) and checks that they are
     the 13 values of REVIEW_PREP_2.md (date_serials_other_columns.csv), all stored as "yes".
  3. Version A: the 13 values missing (the patient moves to the level "missing" of that variable, the frozen rule for
     a missing value). Version B: "yes" kept where the treatment at scan 1 confirms it (D033, D041, D175 chemotherapy;
     H24 radiotherapy); the other 9 values missing. Same code for every row.

Privacy: no identifier, no calendar date, no date-serial value. Keys as in REVIEW_PREP_2.md.
Run: ~/venvs/gate0/bin/python -I -B s2_table_s5.py <out_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
FROZ = H / "paper2_final_results/post_hoc_treatment_strata_20261220"
KIT = H / "paper2_radiogenomics"
for p in (KIT / "lambda_final/mac", KIT / "lambda_amend"):
    sys.path.insert(0, str(p))
sys.path.insert(0, str(KIT / "src"))

G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
RR = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
F = dict(
    rules=FROZ / "RULES.md",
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
EXPECTED = dict(   # part2_table.py lines 43-59 (frozen)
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
FROZEN_FILES = dict(   # the frozen post hoc folder (its SHA256SUMS.txt)
    rules="551751ef8f71092e891054c65433697ab4e567768c37c9d7a033e68db42236e7",
    part2_table="9ed850e255ce7436a9a78814c5d45c31147c46a29eb03d6ab71146be0e8e8b2b",
    table_csv="1c1db923bef3fb1085394204fc33cbf76ee559ae0c4080bcbf1a0d89fa011ac2",
    table_md="faa35ddcc7e81324e5e466cb35b5eb2f61600e925b88cd00d58c2e06f16e7bd2",
)
FROZEN_PATHS = dict(rules=FROZ / "RULES.md", part2_table=FROZ / "part2_table.py", table_csv=FROZ / "table.csv",
                    table_md=FROZ / "table.md")
MAN = G0 / "split/v2/manifest.csv"
MAN_COLS = ["cohort", "scan_id", "timepoint", "age", "sex", "days_since_surgery", "days_scan1_to_scan2",
            "days_scan1_to_rt", "days_chemo_to_scan1", "on_tx_scan1", "on_tx_scan2"]     # no label column
SERIALS_CSV = H / "paper2_radiogenomics/review_prep/followup/date_serials_other_columns.csv"
AMEND_CODE = "085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488"
HEADER = ("Specified in the protocol but not run before unblinding; analysed post hoc after unblinding, descriptive "
          "only. No significance tests.")
MIN_CLASS = 10
NOT_EST = "not estimated (too few patients)"
RT_COL = "Days from Acquistion to Date of first radiation"
CH_COL = "Days from Acquisition to Date of 1st chemo start"
SERIAL = 36500.0
KEEP_B = {("D033", "chemo"), ("D041", "chemo"), ("D175", "chemo"), ("H24", "rt")}
CONFIRM = {"chemo": "chemo", "rt": "RT"}          # treatment at scan 1 that confirms "yes"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stop(msg):
    print(f"STOP: {msg}")
    sys.exit(1)


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
checks, sources = {}, []

# ------------------------------------------------------------------------------------------------ 0. checks
for k, v in FROZEN_FILES.items():
    got = sha(FROZEN_PATHS[k])
    if got != v:
        stop(f"frozen {k} differs: {got}")
    sources.append((str(FROZEN_PATHS[k]), got))
rec = (FROZ / "RULES.md.sha256").read_text().split()[0]
if sha(F["rules"]) != rec:
    stop("RULES.md differs from the SHA-256 recorded before the run")
for k, v in EXPECTED.items():
    got = sha(F[k])
    if got != v:
        stop(f"{k} differs from the frozen SHA-256")
    if k != "rules":
        sources.append((str(F[k]), got))
from g12.common import code_sha256  # noqa: E402
if code_sha256() != AMEND_CODE:
    stop("amendment code differs")
checks["inputs_and_amendment_code_match"] = True

from phaseb_lib import AGE, B, RAD, SEED, VOL, S, fci  # noqa: E402
import phase_b  # noqa: E402
from radiogenomics.clinical import scan_clinical  # noqa: E402  (frozen; part of the amendment code hash)

MODELS = ["armA", RAD, VOL, AGE]
MLAB = {"armA": "arm A", RAD: "radiomics + age (nested)", VOL: "volumes + age", AGE: "age only"}
assert (B, SEED) == (2000, 2026)

# ------------------------------------------------------------------------------------------------ 1. development
L = pd.read_csv(F["labels_dev"], usecols=["patient_id", "idh_binary"])
ydev = {r.patient_id: int(r.idh_binary) for r in L.itertuples() if r.idh_binary in (0, 1)}
D = pd.read_csv(F["detinf"], usecols=["variant", "base_scan", "condition", "patient_id", "visit", "fold", "p_mut"])
D = D.groupby(["variant", "base_scan", "condition", "patient_id", "visit", "fold"]).p_mut.mean().reset_index()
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
if sum(exam_dev.get(p) != A.loc[p, "base_scan"] for p in pid_dev):
    stop("development: Gate 0 first examination differs from arm A's visit-1 examination")
if any(int(O.loc[p, "y_used"]) != ydev[p] for p in pid_dev):
    stop("development: gate0_oof y_used differs from labels_dev idh_binary")
Pdev = pd.DataFrame({"armA": A.loc[pid_dev, "p_mut"].to_numpy()}, index=pid_dev)
for m in (RAD, VOL, AGE):
    Pdev[m] = O.loc[pid_dev, m].to_numpy()

# ------------------------------------------------------------------------------------------------ 2. held-out, UCSD
P = pd.read_csv(F["preds"], usecols=["model", "set", "condition", "visit", "patient_id", "base_scan", "p"])
pat = pd.read_csv(F["patients"], usecols=["patient_id", "split", "idh"])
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
an = phase_b.analysed_ucsd(U)
yu = {r.patient_id: int(r.idh_binary) for r in U.itertuples() if r.patient_id in an}
XU = P[(P.set == "ucsd") & (P.condition == "expert")]
if XU.drop_duplicates(["patient_id", "base_scan"]).patient_id.duplicated().any():
    stop("UCSD: more than one expert examination for a patient")
Wu = XU.pivot_table(index="patient_id", columns="model", values="p")
exam_u = XU.drop_duplicates("patient_id").set_index("patient_id").base_scan
pid_u = sorted(set(XU.patient_id) & an)
if len(pid_u) != 122:
    stop(f"UCSD: {len(pid_u)} analysed patients, expected 122")

# ------------------------------------------------------------------------------------------------ 3. strata values
TX = {"c": "chemo", "rt": "RT", "n": "none"}


def alp_levels(strata_file, exam):
    T = pd.read_parquet(strata_file, columns=["scan_id", "rt_before", "chemo_before", "on_treatment"]).set_index("scan_id")
    if T.index.duplicated().any():
        stop(f"duplicated scan_id in {Path(strata_file).name}")
    if [p for p, s in exam.items() if s not in T.index]:
        stop(f"examinations not in {Path(strata_file).name}")
    lv = lambda v: "missing" if v == "unknown" else v  # noqa: E731
    return {p: {"rt": lv(T.loc[s, "rt_before"]), "chemo": lv(T.loc[s, "chemo_before"]),
                "tx": TX.get(T.loc[s, "on_treatment"], "missing")} for p, s in exam.items()}


xl = pd.read_excel(F["ucsd_xlsx"], sheet_name="Cinical info")
xl.columns = [str(c).strip() for c in xl.columns]
if xl.ID.duplicated().any():
    stop("UCSD clinical table: duplicated ID")
xl = xl.set_index("ID")


def r1(v):
    x = pd.to_numeric(pd.Series([v]), errors="coerce").iloc[0]
    return "missing" if pd.isna(x) else ("yes" if x < 0 else "no")


if [p for p, s in exam_u.items() if s not in xl.index]:
    stop("UCSD: examinations not in the clinical table")
lev = {"Development": alp_levels(F["strata_dev"], {p: exam_dev[p] for p in exam_dev}),
       "Held-out UCSF-ALPTDG": alp_levels(F["strata_ho"], exam_ho.to_dict()),
       "External UCSD-PTGBM": {p: {"rt": r1(xl.loc[s, RT_COL]), "chemo": r1(xl.loc[s, CH_COL])}
                               for p, s in exam_u.items()}}
allp = {"Development": sorted(exam_dev), "Held-out UCSF-ALPTDG": sorted(exam_ho.index),
        "External UCSD-PTGBM": sorted(exam_u.index)}
analysed = {"Development": (pid_dev, ydev, Pdev), "Held-out UCSF-ALPTDG": (pid_ho, yho, Who),
            "External UCSD-PTGBM": (pid_u, yu, Wu)}

# ------------------------------------------------------------------------------------------------ 5. table (frozen code)
VARS = [("rt", "Radiotherapy before the scan", ["yes", "no", "missing"]),
        ("chemo", "Chemotherapy before the scan", ["yes", "no", "missing"]),
        ("tx", "Treatment at the time of the scan", ["chemo", "RT", "none", "missing"])]


def make_table(lev):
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
    return T


def cell(r, m):
    if r["status"] == "estimated":
        return fci((r[f"{m}_auroc"], r[f"{m}_ci_low"], r[f"{m}_ci_high"]))
    return r["status"]


def render_md(T):   # part2_table.py lines 266-292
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
                md.append(f"| {r['variable']} | not available | | | | | " + " | ".join(["not available"] * len(MODELS))
                          + " |")
                continue
            md.append(f"| {r['variable']} | {r['level']} | {r['patients']} | {r['idh_mutant']} | {r['idh_wildtype']} | "
                      f"{r['idh_missing']} | " + " | ".join(cell(r, m) for m in MODELS) + " |")
        md.append("")
    md += ["Variable definitions (RULES.md a): UCSF-ALPTDG, frozen Gate 0 strata tables (clinical.py scan_clinical); "
           "treatment at the time of the scan as coded (chemo / RT / none), no regrouping. UCSD-PTGBM: radiotherapy and "
           "chemotherapy before the scan from the days to first radiation / first chemotherapy start (< 0 yes, >= 0 no, "
           "not a number missing; data_checks.py rule written before unblinding); treatment at the time of the scan not "
           "available in the UCSD table.", ""]
    return "\n".join(md)


# ---- 1. reproduce the frozen table
# (a) the files exactly as part2_table.py wrote them on 21 Dec 09:02 (DECISIONS_LOG.md lines 1866: table.csv
#     4d7d73cc..., table.md bcd43ebe...); (b) the frozen files of today = (a) + the footnote added at Amel's request
#     on 21 Dec 09:13 (DECISIONS_LOG.md lines 1867-1871: one line under the UCSD table in table.md; a last column
#     "note" on the 6 UCSD rows with an IDH-missing count in table.csv; "nothing else changed").
AS_WRITTEN = dict(table_md="bcd43ebe", table_csv="4d7d73cc")
FOOT = ("Footnote: UCSD 'IDH missing' counts patients outside the 122 analysed (IDH not measured); they are not part "
        "of any AUROC.")
T0 = make_table(lev)
md0, csv0 = render_md(T0), T0.to_csv(index=False)
checks["as_written_table_md_sha256"] = hashlib.sha256(md0.encode()).hexdigest()
checks["as_written_table_csv_sha256"] = hashlib.sha256(csv0.encode()).hexdigest()
if not checks["as_written_table_md_sha256"].startswith(AS_WRITTEN["table_md"]):
    stop("table.md as written by part2_table.py not reproduced")
if not checks["as_written_table_csv_sha256"].startswith(AS_WRITTEN["table_csv"]):
    stop("table.csv as written by part2_table.py not reproduced")
fmd = (FROZ / "table.md").read_text().split("\n")
if fmd.count(FOOT) != 1:
    stop("frozen table.md: documented footnote not found once")
i = fmd.index(FOOT)
if fmd[i + 1] != "" or fmd[:i] + fmd[i + 2:] != md0.split("\n"):
    stop("frozen table.md differs from the script output by more than the documented footnote")
Tf = pd.read_csv(FROZ / "table.csv")
if list(Tf.columns) != list(T0.columns) + ["note"] or len(Tf) != len(T0):
    stop("table.csv: columns or rows differ by more than the documented note column")
nn = Tf.note.notna()
if nn.sum() != 6 or set(Tf.cohort[nn]) != {"External UCSD-PTGBM"}:
    stop("table.csv note column differs from the documented footnote")
Tf = Tf.drop(columns="note")
for col in Tf.columns:
    a, b = Tf[col], T0[col]
    if col.endswith(("_auroc", "_ci_low", "_ci_high")) or col in ("patients", "idh_mutant", "idh_wildtype",
                                                                    "idh_missing"):
        ok = np.allclose(pd.to_numeric(a).to_numpy(float), pd.to_numeric(b).astype(float).to_numpy(float), rtol=0,
                         atol=1e-12, equal_nan=True)
    else:
        ok = (a.fillna("").astype(str) == b.fillna("").astype(str)).all()
    if not ok:
        stop(f"table.csv column {col} not reproduced")
checks["as_written_files_reproduced"] = True
checks["frozen_files_equal_as_written_plus_documented_footnote_only"] = True

# ------------------------------------------------------------------------------------------------ 2. the 13 values
man = pd.read_csv(MAN, usecols=MAN_COLS)
man = man[man.cohort == "UCSF-ALPTDG"]
rb = scan_clinical(man).set_index("scan_id")
raw = man.set_index("scan_id")
dkey = {p: f"D{i + 1:03d}" for i, p in enumerate(sorted(ydev))}
hel_all = pat[pat.idh.isin(["mutant", "wildtype"])]
hkey = {p: f"H{i + 1:02d}" for i, p in enumerate(sorted(hel_all.patient_id))}
cohort_of = {"Development": ("development", dkey, exam_dev, F["strata_dev"]),
             "Held-out UCSF-ALPTDG": ("heldout", hkey, exam_ho.to_dict(), F["strata_ho"])}
found = []
for c, (cname, keys, exam, sf) in cohort_of.items():
    Tst = pd.read_parquet(sf, columns=["scan_id", "rt_before", "chemo_before"]).set_index("scan_id")
    for p in allp[c]:
        s = exam[p]
        for var, col, src in (("rt", "rt_before", "days_scan1_to_rt"), ("chemo", "chemo_before", "days_chemo_to_scan1")):
            if rb.loc[s, col] != Tst.loc[s, col]:
                stop(f"rebuilt {col} differs from the Gate 0 strata table")
            v = pd.to_numeric(pd.Series([raw.loc[s, src]]), errors="coerce").iloc[0]
            if np.isfinite(v) and abs(v) > SERIAL:
                if p not in analysed[c][0]:
                    stop("a date serial in a patient who is not analysed")
                found.append((keys[p], var, c, p))
checks["rebuilt_rt_chemo_equal_gate0_strata"] = True
ref = pd.read_csv(SERIALS_CSV)
ref = ref[ref.frozen_variable.isin(["rt_before", "chemo_before"])]
ref_set = {(k, "rt" if v == "rt_before" else "chemo") for k, v in zip(ref.key, ref.frozen_variable)}
if {(k, v) for k, v, *_ in found} != ref_set or len(found) != 13:
    stop(f"the date-serial values found ({len(found)}) differ from date_serials_other_columns.csv")
for k, v, c, p in found:
    if lev[c][p][v] != "yes":
        stop(f"{k} {v}: frozen level is not yes")
for k, v in KEEP_B:
    c, p = next((c, p) for kk, vv, c, p in found if (kk, vv) == (k, v))
    if lev[c][p]["tx"] != CONFIRM[v]:
        stop(f"{k}: treatment at scan 1 does not confirm {v}")
checks["date_serial_values"] = sorted(f"{k} {v}" for k, v, *_ in found)
checks["kept_yes_in_version_B"] = sorted(f"{k} {v}" for k, v in KEEP_B)

# ------------------------------------------------------------------------------------------------ 3. versions
VERS = {"A_13_missing": {(k, v) for k, v, *_ in found},
        "B_confirmed_kept": {(k, v) for k, v, *_ in found} - KEEP_B}
tables = {"frozen": T0}
for vname, miss in VERS.items():
    lv2 = {c: {p: dict(d) for p, d in lev[c].items()} for c in lev}
    for k, v, c, p in found:
        if (k, v) in miss:
            lv2[c][p][v] = "missing"
    tables[vname] = make_table(lv2)
    (out / f"s2_table_s5_{vname}.md").write_text(
        f"<!-- POST HOC SENSITIVITY ({vname}), review preparation 28 Dec 2026: NOT the frozen table. Same code as "
        f"part2_table.py; the date-serial values {sorted(f'{a} {b}' for a, b in miss)} set to missing. -->\n\n"
        + render_md(tables[vname]))
    checks[f"{vname}_set_missing"] = sorted(f"{a} {b}" for a, b in miss)

key_cols = ["cohort", "variable", "level"]
long = []
for vname, T in tables.items():
    for r in T.to_dict("records"):
        row = {"version": vname, **{k: r[k] for k in key_cols}, "patients": r.get("patients"),
               "idh_mutant": r.get("idh_mutant"), "idh_wildtype": r.get("idh_wildtype"), "status": r["status"]}
        for m in MODELS:
            row[f"{m}_auroc"] = r.get(f"{m}_auroc", np.nan)
            row[f"{m}_ci_low"] = r.get(f"{m}_ci_low", np.nan)
            row[f"{m}_ci_high"] = r.get(f"{m}_ci_high", np.nan)
            row[f"{m}_cell"] = cell(r, m)
        long.append(row)
L_ = pd.DataFrame(long)
fz = L_[L_.version == "frozen"].set_index(key_cols)
flags = []
for vname in VERS:
    X = L_[L_.version == vname].set_index(key_cols)
    for k in X.index:
        a, b = fz.loc[k], X.loc[k]
        both = a.status == "estimated" and b.status == "estimated"
        dmax = max(abs(b[f"{m}_auroc"] - a[f"{m}_auroc"]) for m in MODELS) if both else np.nan
        flags.append(dict(version=vname, cohort=k[0], variable=k[1], level=k[2],
                          counts_changed=bool(str(a.patients) != str(b.patients) or str(a.idh_mutant) != str(b.idh_mutant)),
                          max_abs_auroc_change=dmax,
                          auroc_change_ge_0_01=bool(both and dmax >= 0.01 - 1e-12),
                          crosses_10_10_rule=bool(a.status != b.status)))
FL = pd.DataFrame(flags)
L_.to_csv(out / "s2_table_s5_sensitivity.csv", index=False, float_format="%.6f")
FL.to_csv(out / "s2_table_s5_flags.csv", index=False, float_format="%.6f")
checks["rows_with_changed_counts"] = {v: int(FL[FL.version == v].counts_changed.sum()) for v in VERS}
def names(sel):
    return [f"{r.cohort} / {r.variable} / {r.level}" for r in FL[sel].itertuples()]


checks["rows_with_auroc_change_ge_0_01"] = {v: names((FL.version == v) & FL.auroc_change_ge_0_01) for v in VERS}
checks["rows_crossing_10_10_rule"] = {v: names((FL.version == v) & FL.crosses_10_10_rule) for v in VERS}
checks["rows_with_changed_counts_list"] = {v: names((FL.version == v) & FL.counts_changed) for v in VERS}
(out / "s2_checks.json").write_text(json.dumps(checks, indent=1, default=str))
pd.DataFrame(sources + [(str(MAN), sha(MAN)), (str(SERIALS_CSV), sha(SERIALS_CSV))],
             columns=["path", "sha256"]).to_csv(out / "s2_sources.csv", index=False)
print("Table S5: frozen table.csv and table.md reproduced; versions written")
print(json.dumps({k: v for k, v in checks.items() if k.startswith("rows_")}, indent=1))
