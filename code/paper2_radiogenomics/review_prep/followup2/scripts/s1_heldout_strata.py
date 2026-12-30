"""POST HOC sensitivity check (review preparation, 28 Dec 2026), S1 part 2: held-out time-since-surgery strata.
Read only. No model fitting, no inference. Nothing frozen is changed.

Starts from the frozen Phase B function phase_b.strata_block (lambda_final/mac/phase_b.py lines 205-232; row 7 of
REPORT_FINAL.md, section 7), called unchanged, with the frozen predictions, labels, thresholds and the Gate 0 locked
held-out strata table (as phase_b.run, lines 361-362).

  0. Checks the SHA-256 of the frozen code, report and inputs.
  1. Reproduces REPORT_FINAL.md section 7 line for line. Stops on any difference.
  2. Finds the flagged held-out patient by rule (visit-1 value negative or above 36,500 days) and checks that it is
     H14 (REVIEW_PREP_2.md).
  3. Versions A and B (identical for the held-out set: H14 is missing in both): H14's value set to missing; the frozen
     cut 729.5631944444467 days is kept (phase_b.TSS_CUT). The frozen function is called again; the AUROC rows are
     also recomputed here with the same frozen statistics and must equal the function's lines.

Privacy: no identifier, no calendar date. H keys as in REVIEW_PREP.md / REVIEW_PREP_2.md (sorted over the held-out
patients of the split with an IDH label).
Run: ~/venvs/gate0/bin/python -I -B s1_heldout_strata.py <out_dir>
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home()
MAC = H / "paper2_radiogenomics/lambda_final/mac"
for p in (MAC, H / "paper2_radiogenomics/lambda_amend"):
    sys.path.insert(0, str(p))
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
RR = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
F = dict(phase_b=MAC / "phase_b.py", phaseb_lib=MAC / "phaseb_lib.py", preds=RR / "predictions_all_conditions.csv",
         report=RR / "REPORT_FINAL.md", strata_ho=G0 / "tables/LOCKED_heldout_strata.parquet",
         patients=G0 / "split/v2/patients.csv",
         thr=H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json",
         stats=H / "paper2_radiogenomics/lambda_amend/g12/stats.py")
EXPECT = dict(
    phase_b="ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954",
    phaseb_lib="6c726fc9696b076074fbad612be499d17e943ad9217d55be876a0c534c07dea5",
    preds="d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e",
    report="2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d",
    strata_ho="ca8c5edaf6cbfa6637d8ec09aeae63298bedecc7fbc3e37078cee20c2eec5a44",
    patients="31105c4300398b86169c3e0419694ee4f165d8a3a24fd09a25873d0c0fb525ff",
    thr="731286b410b9c688bcb18149a9d7bfc24c4ede429275442abed171fcba99133b",
    stats="8a738331e43872f433896023c3af2ed26905339e6aea78d82d56f76ea32c64d6",
)
SERIAL = 36500.0


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def stop(msg):
    print(f"STOP: {msg}")
    sys.exit(1)


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
checks, sources = {}, []
for k, v in EXPECT.items():
    got = sha(F[k])
    if got != v:
        stop(f"{k} SHA-256 {got} differs from {v}")
    sources.append((str(F[k]), got))

import phase_b  # noqa: E402  (frozen; read only)
from phaseb_lib import B, LABEL, RAD, SEED, VOL, S, fci, f3  # noqa: E402

assert (B, SEED) == (2000, 2026)
TSS_CUT = phase_b.TSS_CUT

# ---- inputs, as phase_b.run (labels by column name only)
P = pd.read_csv(F["preds"])
pat = pd.read_csv(F["patients"], usecols=["patient_id", "split", "idh"])
pat = pat[pat.split == "heldout"]
y = {r.patient_id: (1 if r.idh == "mutant" else 0) for r in pat.itertuples() if r.idh in ("mutant", "wildtype")}
t = phase_b.frozen_thresholds()
thr = {"armA": t["armA"], "armC": t["armC"], "robust": t["robust"], "imaging_only": t["imaging_only"],
       RAD: t[RAD], VOL: t[VOL], phase_b.AGE: t[phase_b.AGE]}
Lst = pd.read_parquet(F["strata_ho"])
st = dict(zip(Lst.scan_id, Lst.since_surgery_days))

# ---- 1. reproduce REPORT_FINAL section 7
rep = F["report"].read_text().splitlines()
i0 = rep.index("## 7. Time-since-surgery strata (descriptive; Gates 1-2 addendum item 3)")
i1 = next(i for i in range(i0 + 1, len(rep)) if rep[i].startswith("## "))
frozen_md = phase_b.strata_block(P, y, thr, st)
if [ln for ln in frozen_md if ln.strip()] != [ln for ln in rep[i0:i1] if ln.strip()]:
    stop("REPORT_FINAL.md section 7 not reproduced")
checks["report_final_section_7_reproduced"] = True

# ---- 2. keys and the flagged patient
hel_all = pat[pat.idh.isin(["mutant", "wildtype"])]
hkey = {p: f"H{i + 1:02d}" for i, p in enumerate(sorted(hel_all.patient_id))}      # same mapping as REVIEW_PREP
X1 = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)].drop_duplicates("patient_id")
exam = X1.set_index("patient_id").base_scan
an = sorted(p for p in exam.index if y.get(p) in (0, 1))
if len(an) != 46:
    stop(f"{len(an)} analysed held-out patients, expected 46")
v1 = exam.map(st)
flag = sorted(hkey[p] for p in an if v1[p] < 0 or v1[p] > SERIAL)
if flag != ["H14"]:
    stop(f"flagged held-out patients {flag}, expected ['H14']")
checks["flagged_heldout"] = flag
checks["H14_idh"] = "mutant" if y[{v: k for k, v in hkey.items()}["H14"]] else "wildtype"
checks["missing_in_frozen_table"] = int(v1.loc[an].isna().sum())

# ---- 3. versions
h14 = {v: k for k, v in hkey.items()}["H14"]
st_a = dict(st)
st_a[exam[h14]] = np.nan
W1 = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)] \
    .pivot_table(index="patient_id", columns="model", values="p")          # as strata_block, line 208
rows, mds = [], {}
for vname, stv in (("frozen", st), ("A_all_flagged_missing", st_a), ("B_known_strata_kept", st_a)):
    md = phase_b.strata_block(P, y, thr, stv)
    mds[vname] = md
    tss = exam.map(stv)
    for nm, sel in (("<= 729.56", tss <= TSS_CUT), ("> 729.56", tss > TSS_CUT)):
        pid = sorted(p for p in sel[sel].index if y.get(p) in (0, 1))
        yy = np.array([y[p] for p in pid])
        base = dict(version=vname, cohort="heldout", stratum=nm, n=len(pid), idh_mutant=int(yy.sum()),
                    idh_wildtype=int((yy == 0).sum()))
        idx = S.boot_idx(yy, B, SEED)
        a_arm = W1.loc[pid, "armA"].to_numpy()
        for m in ("armA", RAD, VOL):
            p = W1.loc[pid, m].to_numpy()
            a = S.auc_ci(yy, p, idx)
            rows.append({**base, "measure": f"AUROC {m}", "estimate": a[0], "ci_low": a[1], "ci_high": a[2],
                         "delong_p": np.nan, "formatted": fci(a)})
            if m == "armA":
                line = f"| {LABEL[m]} | {fci(a)} | | |"
            else:
                dd, pv = S.auc_diff_ci(yy, a_arm, p, idx), S.delong(yy, a_arm, p)
                rows.append({**base, "measure": f"difference armA minus {m}", "estimate": dd[0], "ci_low": dd[1],
                             "ci_high": dd[2], "delong_p": pv, "formatted": f"{fci(dd)} (DeLong p {f3(pv, 4)})"})
                line = f"| {LABEL[m]} | {fci(a)} | {fci(dd)} (arm A minus) | {f3(pv, 4)} |"
            if line not in md:
                stop(f"{vname} {nm}: recomputed row differs from the frozen function: {line}")
    checks[f"{vname}_patients_without_value"] = int(exam.loc[an].map(stv).isna().sum())
checks["versions_rows_equal_frozen_function"] = True
pd.DataFrame(rows).to_csv(out / "s1_heldout_strata.csv", index=False, float_format="%.6f")
(out / "s1_heldout_strata_frozen_function_output.md").write_text(
    "\n\n".join(f"<!-- {k}: output of the frozen phase_b.strata_block -->\n" + "\n".join(v) for k, v in mds.items()))
(out / "s1_heldout_checks.json").write_text(json.dumps(checks, indent=1, default=str))
pd.DataFrame(sources, columns=["path", "sha256"]).to_csv(out / "s1_heldout_sources.csv", index=False)
print("held-out strata: REPORT_FINAL section 7 reproduced; versions written")
print(json.dumps(checks, indent=1))
