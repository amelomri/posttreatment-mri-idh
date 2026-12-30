"""POST HOC sensitivity check (review preparation, 28 Dec 2026), S1 part 1: development time-since-surgery strata.
Read only. No model fitting, no inference, no test of a new hypothesis. Nothing frozen is changed.

Starts from the frozen analysis that produced the development strata of the paper: the Gates 1-2 addendum, item 3,
lambda_gate12/mac/addendum_gate12.py lines 53-91 (output: paper2_gate12_results/MERGED/REPORT_ADDENDUM.md section 3).
That script writes into the MERGED folder, so it is not run; its lines 53-91 are repeated here with the same frozen
g12 functions (evaluate.variant_preds / first_last / true_y, inputs.gate0_oof / scans, stats.boot_idx / auc_ci /
auc_diff_ci / delong) and the same settings (2,000 resamples, seed 2026, from configs/gate12.yaml).

  0. Checks the SHA-256 of the frozen code, report and inputs.
  1. Reproduces REPORT_ADDENDUM.md sections 1-2 and 3 (AUROC rows) string for string. Stops on any difference.
  2. Checks that the frozen cut (median of the development first examinations) equals TSS_CUT of phase_b.py line 48.
  3. Finds the flagged patients by rule (value above 36,500 days = date serial, or negative) and checks that they are
     the 7 development patients of REVIEW_PREP_2.md (D017, D021, D024, D032, D033, D035, D186).
  4. Recomputes the strata with the frozen cut 729.5631944444467 days (not re-estimated):
       version A: all 7 flagged values missing (in neither stratum);
       version B: D021, D024, D033 kept in "> 729.56" (firm lower bound); D017, D032, D035, D186 missing.

Privacy: no identifier, no calendar date, no date-serial value is written. Keys D001-D189 = sorted identifiers of the
development labels, as in REVIEW_PREP_2.md.
Run: ~/venvs/gate0/bin/python -I -B s1_dev_strata.py <out_dir>
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
KIT = H / "paper2_radiogenomics/lambda_gate12"
RUNDIR = H / "paper2_gate12_results/MERGED"
INP = H / "paper2_gate12_bundle/inputs"
STRATA = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/tables/strata_dev.parquet"
ADD = KIT / "mac/addendum_gate12.py"
REP = RUNDIR / "REPORT_ADDENDUM.md"
PHASEB = H / "paper2_radiogenomics/lambda_final/mac/phase_b.py"
EXPECT = {
    ADD: "18faf69fb073b4db9cc6219824e8f99bec4ff72df5bf9078562ce59ea4227e23",
    REP: "cde94992650467c8abe08a61cc01738fcdfd55c8037db89c517f6a8c1a6231a1",
    STRATA: "b302820d0531104cfdad2e3e8f57d4866fb0344c050ecde19c5465f26324ec5a",
    PHASEB: "ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954",
}
TSS_CUT = 729.5631944444467          # phase_b.py line 48 (checked against the file text below)
SERIAL = 36500.0
FLAG_EXPECTED = ["D017", "D021", "D024", "D032", "D033", "D035", "D186"]
KEEP_B = ["D021", "D024", "D033"]    # stratum certain from the firm lower bound (REVIEW_PREP_2.md section 2.2)
RAD, VOL = "radiomics+age__nested", "volumetric+age__logreg"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stop(msg):
    print(f"STOP: {msg}")
    sys.exit(1)


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
checks, sources = {}, []

# ------------------------------------------------------------------------------------------------ 0. hashes
for p, v in EXPECT.items():
    got = sha(p)
    if got != v:
        stop(f"{p} SHA-256 {got} differs from {v}")
    sources.append((str(p), got))
if f"TSS_CUT = {TSS_CUT!r}" not in PHASEB.read_text():
    stop("TSS_CUT differs from phase_b.py line 48")
sums = {ln.split()[1]: ln.split()[0] for ln in (INP / "SHA256SUMS_inputs").read_text().splitlines() if ln.strip()}
for n in ("dev_scans.csv", "ages_dev.csv", "labels_dev.csv", "gate0_oof_alptdg.csv", "splits_v2.json"):
    got = sha(INP / n)
    if got != sums[n]:
        stop(f"{n} differs from SHA256SUMS_inputs")
    sources.append((str(INP / n), got))
sources.append((str(INP / "SHA256SUMS_inputs"), sha(INP / "SHA256SUMS_inputs")))
for f in ("g12/evaluate.py", "g12/inputs.py", "g12/stats.py", "g12/common.py", "g12/jobs.py", "configs/gate12.yaml"):
    sources.append((str(KIT / f), sha(KIT / f)))

os.environ["G12_RUN"] = str(RUNDIR)
os.environ["G12_INPUTS"] = str(INP)
sys.path.insert(0, str(KIT))
from g12 import evaluate as E, inputs, stats as S  # noqa: E402  (frozen Gates 1-2 kit; read only)
from g12.common import cfg, code_sha256  # noqa: E402

lock = json.loads((INP / "gate12_lock.json").read_text())
checks["gate12_code_sha256_now"] = code_sha256()
checks["gate12_code_sha256_lock"] = lock["code_sha256"]
checks["gate12_code_equals_lock"] = checks["gate12_code_sha256_now"] == lock["code_sha256"]
sources.append((str(INP / "gate12_lock.json"), sha(INP / "gate12_lock.json")))

fmt, fci = E.fmt, E.fci
C = cfg()
B, seed = C["statistics"]["bootstrap"], C["statistics"]["seed"]
if (B, seed) != (2000, 2026):
    stop("bootstrap settings differ")
for k in E.all_folds():
    for s in E.seeds_of("armA"):
        f = E.job_dir(E.train_id("armA", "true", k, s)) / "oof_predictions.csv"
        sources.append((str(f), sha(f)))

# ------------------------------------------------------------------------------------------------ 1. reproduce
W = E.variant_preds("armA")
if W is None:
    stop("arm A predictions incomplete")
O = inputs.gate0_oof().set_index("patient_id")
F, _ = E.first_last(W)
pids = F.patient_id.tolist()
y = E.true_y(pids)
idx = S.boot_idx(y, B, seed)
P = {"arm A": F.p.to_numpy(), RAD: O.loc[pids, RAD].to_numpy(), VOL: O.loc[pids, VOL].to_numpy()}
rep = REP.read_text().splitlines()
mine = [f"| {k} | {fci(S.auc_ci(y, v, idx))} |" for k, v in P.items()]
for ln in mine:
    if ln not in rep:
        stop(f"section 1-2 row not reproduced: {ln}")

st = pd.read_parquet(STRATA)[["scan_id", "since_surgery_days"]]
dev = inputs.scans()
first = dev[dev.visit == 1][["patient_id", "scan_id"]].merge(st, on="scan_id", how="left")
med = float(np.nanmedian(first.since_surgery_days))
days = first.set_index("patient_id").since_surgery_days
d0 = days.loc[pids].to_numpy()


def stratum_rows(d, cut):
    """the frozen lines 79-89, returning numbers and the frozen formatted line"""
    res = []
    for lbl, m in ((f"<= median ({cut:.0f} d)", d <= cut), (f"> median ({cut:.0f} d)", d > cut)):
        ys = y[m]
        r = dict(stratum="<= 729.56" if "<=" in lbl else "> 729.56", n=int(m.sum()), idh_mutant=int(ys.sum()),
                 idh_wildtype=int((ys == 0).sum()))
        if len(set(ys)) < 2:
            r["line"] = f"| {lbl} | {int(m.sum())} ({int(ys.sum())}) | n/a (one class) | | | | |"
            res.append(r)
            continue
        ix = S.boot_idx(ys, B, seed)
        pa, pr, pv = P["arm A"][m], P[RAD][m], P[VOL][m]
        r["auc"] = {"armA": S.auc_ci(ys, pa, ix), RAD: S.auc_ci(ys, pr, ix), VOL: S.auc_ci(ys, pv, ix)}
        r["diff"] = {"armA minus " + RAD: (S.auc_diff_ci(ys, pa, pr, ix), S.delong(ys, pa, pr)),
                     "armA minus " + VOL: (S.auc_diff_ci(ys, pa, pv, ix), S.delong(ys, pa, pv))}
        r["line"] = (f"| {lbl} | {int(m.sum())} ({int(ys.sum())}) | {fci(r['auc']['armA'])} | {fci(r['auc'][RAD])} | "
                     f"{fci(r['auc'][VOL])} | {fci(r['diff']['armA minus ' + RAD][0])} "
                     f"({fmt(r['diff']['armA minus ' + RAD][1], 4)}) | {fci(r['diff']['armA minus ' + VOL][0])} "
                     f"({fmt(r['diff']['armA minus ' + VOL][1], 4)}) |")
        res.append(r)
    return res


frozen = stratum_rows(d0, med)
for r in frozen:
    if r["line"] not in rep:
        stop(f"section 3 row not reproduced: {r['line']}")
checks["report_addendum_sections_1_2_and_3_reproduced"] = True
checks["frozen_rows"] = [r["line"] for r in frozen]

# ------------------------------------------------------------------------------------------------ 2. the cut
checks["frozen_median_minus_TSS_CUT"] = med - TSS_CUT
if abs(med - TSS_CUT) > 1e-9:
    stop("the frozen median differs from TSS_CUT")
checks["development_first_exams_in_median"] = int(first.since_surgery_days.notna().sum())

# ------------------------------------------------------------------------------------------------ 3. keys, flags
Ld = pd.read_csv(INP / "labels_dev.csv", usecols=["patient_id", "idh_binary"])
ydev = {p: int(v) for p, v in zip(Ld.patient_id, Ld.idh_binary) if v in (0, 1)}
dkey = {p: f"D{i + 1:03d}" for i, p in enumerate(sorted(ydev))}
if set(pids) != set(ydev) or any(ydev[p] != int(v) for p, v in zip(pids, y)):
    stop("analysed patients or labels differ from labels_dev.csv")
flag = [p for p, v in zip(pids, d0) if v > SERIAL or v < 0]
if sorted(dkey[p] for p in flag) != FLAG_EXPECTED:
    stop(f"flagged patients {sorted(dkey[p] for p in flag)} differ from {FLAG_EXPECTED}")
if np.isnan(d0).any():
    stop("a development value is missing in the frozen table")
kd = {v: k for k, v in dkey.items()}
for k in KEEP_B:
    if not days[kd[k]] > TSS_CUT:
        stop(f"{k} is not in the > 729.56 stratum")
checks["flagged_development"] = FLAG_EXPECTED
checks["flagged_idh"] = {dkey[p]: ("mutant" if ydev[p] else "wildtype") for p in sorted(flag, key=dkey.get)}

# ------------------------------------------------------------------------------------------------ 4. versions
VERS = {"frozen": [], "A_all_7_missing": FLAG_EXPECTED, "B_known_strata_kept": [k for k in FLAG_EXPECTED
                                                                                  if k not in KEEP_B]}
rows = []
for vname, miss in VERS.items():
    d = d0.copy()
    mset = {kd[k] for k in miss}
    d[np.array([p in mset for p in pids])] = np.nan
    res = frozen if vname == "frozen" else stratum_rows(d, TSS_CUT)
    checks[f"{vname}_set_missing"] = miss
    checks[f"{vname}_in_no_stratum"] = int(np.isnan(d).sum())
    for r in res:
        base = dict(version=vname, cohort="development", stratum=r["stratum"], n=r["n"], idh_mutant=r["idh_mutant"],
                    idh_wildtype=r["idh_wildtype"])
        for m, a in r.get("auc", {}).items():
            rows.append({**base, "measure": f"AUROC {m}", "estimate": a[0], "ci_low": a[1], "ci_high": a[2],
                         "delong_p": np.nan, "formatted": fci(a)})
        for m, (a, p) in r.get("diff", {}).items():
            rows.append({**base, "measure": f"difference {m}", "estimate": a[0], "ci_low": a[1], "ci_high": a[2],
                         "delong_p": p, "formatted": f"{fci(a)} (DeLong p {fmt(p, 4)})"})
T = pd.DataFrame(rows)
T.to_csv(out / "s1_dev_strata.csv", index=False, float_format="%.6f")

# plain checks of the paper's statements, per version
stm = {}
for vname in VERS:
    X = T[T.version == vname]
    e = X[X.stratum == "<= 729.56"].set_index("measure")
    l_ = X[X.stratum == "> 729.56"].set_index("measure")
    stm[vname] = dict(
        counts=f"{int(e.n.iloc[0])} ({int(e.idh_mutant.iloc[0])} mutant) / {int(l_.n.iloc[0])} "
               f"({int(l_.idh_mutant.iloc[0])} mutant)",
        late_lower_for_every_model=bool(all(l_.loc[f"AUROC {m}", "estimate"] < e.loc[f"AUROC {m}", "estimate"]
                                            for m in ("armA", RAD, VOL))),
        any_difference_p_below_0_05=bool((X.delong_p < 0.05).any()),
        any_difference_ci_excludes_0=bool(((X.measure.str.startswith("difference")) &
                                           ((X.ci_low > 0) | (X.ci_high < 0))).any()))
checks["paper_statements"] = stm
(out / "s1_dev_checks.json").write_text(json.dumps(checks, indent=1, default=str))
pd.DataFrame(sources, columns=["path", "sha256"]).to_csv(out / "s1_dev_sources.csv", index=False)
print("development strata: frozen reproduced; versions A and B written")
print(json.dumps(stm, indent=1))
