"""Figures of 21 Dec 2026 (read-only). Frozen predictions, labels and masks only: no new statistics, no tests, no model
fitting. Writes only into this folder; no patient identifier in any figure, CSV, log or file name. Revised 21 Dec after
Amel's review: public model names only; calibration = UCSD frozen deciles only; figure e = largest held-out case.

  1  ucsd_sensitivity_ci.csv: UCSD-PTGBM sensitivity (and specificity) 95% CI, copied verbatim from REPORT_FINAL row 14
  a  ROC curves, expert masks, first post-treatment examination: held-out UCSF-ALPTDG (46), UCSD-PTGBM (122)
  b  calibration: UCSD-PTGBM frozen reliability tables (deciles) only
  c  age by IDH class: development (189), held-out (46), UCSD (122)
  d  P(expert mask) vs P(independent automatic mask), held-out + UCSD pooled, frozen thresholds
  e  axial T1c of the held-out examination whose RT-Transformer + age prediction moved most after relabelling a false ET
     component > 200 voxels of the independent automatic mask (frozen condition masks; T1c from the UCSF-ALPTDG zip)

  cd ~/paper2_final_results/figures_20261221 && PYTHONDONTWRITEBYTECODE=1 ~/venvs/gate0/bin/python -I -B make_figures.py > run.log"""
import gzip
import hashlib
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from sklearn.metrics import roc_auc_score, roc_curve  # noqa: E402

H = Path.home()
OUT = Path(__file__).resolve().parent
KIT = H / "paper2_radiogenomics"
sys.path.insert(0, str(KIT / "lambda_final/mac"))
G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs"
RR = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
SH = H / "paper2_final_results/L2/final_20261218_2210/shared"
PA = SH / "PHASE_A"
BUNDLE = H / "paper2_final_bundle/inputs"
ZIP = H / "Downloads/UCSF_POSTOP_GLIOMA_DATASET_FINAL_v1.0.zip"
ET = 3                                   # lambda_final/fin/conds.py line 8: 1 NETC, 2 SNFH, 3 ET, 4 RC


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def listed(sums, rel):
    for ln in Path(sums).read_text().splitlines():
        h, _, name = ln.partition("  ")
        if name.lstrip("./") == rel:
            return h
    return None


def stop(msg):
    print(f"STOP: {msg}")
    sys.exit(1)


RAD, VOL, AGE = "radiomics+age__nested", "volumetric+age__logreg", "age_only"
F = {  # name: (path, expected SHA-256, source of the expected value)
    "phase_b.py": (KIT / "lambda_final/mac/phase_b.py",
                   "ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954", "code freeze 20261219_0331"),
    "phaseb_lib.py": (KIT / "lambda_final/mac/phaseb_lib.py",
                      "6c726fc9696b076074fbad612be499d17e943ad9217d55be876a0c534c07dea5", "code freeze 20261219_0331"),
    "predictions_all_conditions.csv": (RR / "predictions_all_conditions.csv",
                                       "d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e", "DECISIONS_LOG 19 Dec"),
    "primary.csv": (RR / "primary.csv", "fffc20c8f0154325b355b9fd58803935b11d915620be4d0f66743928e4a35e65",
                    "DECISIONS_LOG 19 Dec"),
    "REPORT_FINAL.md": (RR / "REPORT_FINAL.md", "2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d",
                        "DECISIONS_LOG 19 Dec 10:05"),
    "calibration_deciles_armA.csv": (RR / "calibration_deciles_armA.csv",
                                     "d4d4b0c883c307ae123a88c89ab4a17f6c464d5fcc75fc8797df528e7a62d73d", "DECISIONS_LOG line 1706"),
    f"calibration_deciles_{RAD}.csv": (RR / f"calibration_deciles_{RAD}.csv",
                                       "25c674d61cd6210805698a38c7b4af532e8f0eab75d58de9151535bbff9a6952", "DECISIONS_LOG line 1709"),
    f"calibration_deciles_{VOL}.csv": (RR / f"calibration_deciles_{VOL}.csv",
                                       "b12137845e33557c10cb4121b0bb937f1f9f1dfd9ceb3b0169266b8760448eb7", "DECISIONS_LOG line 1711"),
    f"calibration_deciles_{AGE}.csv": (RR / f"calibration_deciles_{AGE}.csv",
                                       "7a1b19dd2821aba922144fd77bc1fb668bae99750540406021a9430aea0c3597", "DECISIONS_LOG line 1705"),
    "final_thresholds_deterministic.json": (H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json",
                                            "731286b410b9c688bcb18149a9d7bfc24c4ede429275442abed171fcba99133b",
                                            "DECISIONS_LOG line 489"),
    "labels_dev.csv": (H / "paper2_amend_bundle/inputs/labels_dev.csv",
                       "6d7fd83858074a051fae200eb01e4c8b2fbbb3a4dd2e7006ced9799fefa372cb", "amend_lock.json"),
    "gate0_oof_alptdg.csv": (H / "paper2_amend_bundle/inputs/gate0_oof_alptdg.csv",
                             "c15fb63f90ef3fb7ce690542efc5ffe12fe697c2b07ef618c97cdcba5b418db4", "amend_lock.json"),
    "ucsd_patients_appendix_b.csv": (H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv",
                                     "3ea1a64af9e05e364011b9558542257ec30a73e498f125a5497b43a39a75b51c", "LISTS_PROVENANCE.json"),
    "final_scans.csv": (BUNDLE / "final_scans.csv", listed(BUNDLE / "SHA256SUMS_inputs", "final_scans.csv"),
                        "final bundle SHA256SUMS_inputs"),
}
for rel in ("split/v2/patients.csv", "tables/age_dev.parquet", "tables/LOCKED_heldout_age.parquet",
            "tables/pyradiomics_dev.parquet"):
    F[rel] = (G0 / rel, listed(G0 / "SHA256SUMS", rel), "Gate 0 outputs/SHA256SUMS")
for rel in ("conditions.csv", "mask_components.csv", "mask_qc.csv"):
    F[f"PHASE_A/{rel}"] = (PA / rel, listed(PA / "SHA256SUMS", rel), "PHASE_A/SHA256SUMS (39f697fe…)")
if sha(PA / "SHA256SUMS") != "39f697fe57da61a0512129228e92e904172ce2e1713c2b59891ac801dbe62dc5":
    stop("PHASE_A/SHA256SUMS differs from the A4 record")

print("# input check")
bad = 0
for k, (p, exp, src) in F.items():
    got = sha(p)
    bad += got != exp
    print(f"{'MATCH   ' if got == exp else 'MISMATCH'} {k}  {got}  (expected from: {src})")
if bad:
    stop(f"{bad} input(s) differ from their frozen SHA-256")

from phaseb_lib import LABEL, component_voxels, fci  # noqa: E402  (frozen)
import phase_b  # noqa: E402  (frozen: frozen_thresholds, analysed_ucsd)

MODELS = ["armA", RAD, VOL, AGE]
MLAB = {"armA": "RT-Transformer + age", RAD: "Radiomics + age", VOL: "Volumes + age", AGE: "Age only"}
COL = {"armA": "#257de0", RAD: "#f47230", VOL: "#00b894", AGE: "#f2a600"}      # categorical slots 1-4 (validated)
LS = {"armA": "-", RAD: "--", VOL: "-.", AGE: ":"}                             # secondary encoding (print, CVD)
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 8.5, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "pdf.fonttype": 42,
                     "legend.frameon": False, "axes.titlesize": 9})
thr = phase_b.frozen_thresholds()                    # checks final_thresholds_deterministic.json (731286b4)


def save(fig, stem):
    fig.savefig(OUT / f"{stem}.png", dpi=300, bbox_inches="tight", metadata={"Software": None})
    fig.savefig(OUT / f"{stem}.pdf", bbox_inches="tight", metadata={"CreationDate": None, "Producer": None,
                                                                    "Creator": None})
    plt.close(fig)


# ------------------------------------------------------------------------------------------------ cohorts
P = pd.read_csv(F["predictions_all_conditions.csv"][0],
                usecols=["model", "set", "condition", "visit", "patient_id", "base_scan", "p"])
pat = pd.read_csv(F["split/v2/patients.csv"][0], usecols=["patient_id", "split", "idh"])     # columns by name only
pat = pat[pat.split == "heldout"]
yh = {r.patient_id: (1 if r.idh == "mutant" else 0) for r in pat.itertuples() if r.idh in ("mutant", "wildtype")}
Xh = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)]
Wh = Xh.pivot_table(index="patient_id", columns="model", values="p")
exam_h = Xh.drop_duplicates("patient_id").set_index("patient_id").base_scan
pid_h = sorted(set(Xh.patient_id) & set(yh))
U = pd.read_csv(F["ucsd_patients_appendix_b.csv"][0], usecols=["patient_id", "idh", "idh_src"])
U = U.rename(columns={"idh_src": "idh_provenance"}).assign(cohorts="UCSD-PTGBM")
U["idh_binary"] = np.where(U.idh == "mutant", 1, np.where(U.idh == "wildtype", 0, -1))
an = phase_b.analysed_ucsd(U)                                                    # frozen analysed set (row 14)
yu = {r.patient_id: int(r.idh_binary) for r in U.itertuples() if r.patient_id in an}
Xu = P[(P.set == "ucsd") & (P.condition == "expert")]
Wu = Xu.pivot_table(index="patient_id", columns="model", values="p")
exam_u = Xu.drop_duplicates("patient_id").set_index("patient_id").base_scan
pid_u = sorted(set(Xu.patient_id) & an)
L = pd.read_csv(F["labels_dev.csv"][0], usecols=["patient_id", "idh_binary"])
yd = {r.patient_id: int(r.idh_binary) for r in L.itertuples() if r.idh_binary in (0, 1)}
O = pd.read_csv(F["gate0_oof_alptdg.csv"][0], usecols=["patient_id"])
pid_d = sorted(set(O.patient_id) & set(yd))
if (len(pid_d), len(pid_h), len(pid_u)) != (189, 46, 122):
    stop(f"cohort sizes {len(pid_d)}, {len(pid_h)}, {len(pid_u)}; expected 189, 46, 122")
COH = {"Held-out UCSF-ALPTDG": (pid_h, yh, Wh), "External UCSD-PTGBM": (pid_u, yu, Wu)}
print(f"\ncohorts: development {len(pid_d)}, held-out {len(pid_h)}, UCSD {len(pid_u)} (as REPORT_FINAL)")


def title(c, pid, y):
    yy = np.array([y[p] for p in pid])
    return f"{c}\n{len(pid)} patients ({int(yy.sum())} IDH-mutant / {int((yy == 0).sum())} IDH-wildtype)"


# ------------------------------------------------------------------------------------------------ 1. copied CIs
rep = F["REPORT_FINAL.md"][0].read_text().splitlines()
s14 = next(i for i, ln in enumerate(rep) if ln.startswith("## 14."))
inv = {v: k for k, v in LABEL.items()}
rows14 = []
for i in range(s14 + 1, len(rep)):
    ln = rep[i]
    if ln.startswith("## "):
        break
    c = [x.strip() for x in ln.strip().strip("|").split("|")]
    if ln.startswith("| ") and len(c) == 6 and c[0] in inv and "(" in c[1]:
        rows14.append(dict(model=inv[c[0]], label=c[0], patients_mut_wt=c[1], auroc_95ci=c[2], sensitivity_95ci=c[3],
                           specificity_95ci=c[4], tp_fn_tn_fp=c[5], source=f"REPORT_FINAL.md line {i + 1}"))
    elif rows14 and not ln.startswith("|"):
        break
R14 = pd.DataFrame(rows14)
R14["bootstrap"] = ("same resamples as specificity: phaseb_lib.model_row, one set of 2,000 patient resamples "
                    "stratified by IDH, seed 2026 (copied, not recomputed)")
R14.to_csv(OUT / "ucsd_sensitivity_ci.csv", index=False)
print(f"\n1. UCSD sensitivity 95% CI copied for {len(R14)} models from REPORT_FINAL lines "
      f"{R14.source.iloc[0].split()[-1]}-{R14.source.iloc[-1].split()[-1]}")
auc_ucsd = dict(zip(R14.model, R14.auroc_95ci))
prim = pd.read_csv(F["primary.csv"][0]).set_index("model")
auc_ho = {m: fci(tuple(prim.loc[m, ["auc", "lo", "hi"]])) for m in MODELS}

# ------------------------------------------------------------------------------------------------ a. ROC
fig, axs = plt.subplots(1, 2, figsize=(9.2, 5.6))
rows = []
for ax, (c, (pid, y, W)) in zip(axs, COH.items()):
    yy = np.array([y[p] for p in pid])
    leg = auc_ho if c.startswith("Held-out") else auc_ucsd
    for m in MODELS:
        p = W.loc[pid, m].to_numpy(float)
        fpr, tpr, cut = roc_curve(yy, p, drop_intermediate=False)
        a = roc_auc_score(yy, p)
        if abs(a - float(leg[m].split()[0])) > 5e-4:
            stop(f"{c} {m}: AUROC {a:.4f} does not match the frozen value {leg[m]}")
        ax.plot(fpr, tpr, LS[m], color=COL[m], lw=1.6, drawstyle="steps-post", label=f"{MLAB[m]}: AUROC {leg[m]}")
        rows += [dict(cohort=c, model=MLAB[m], point=k, fpr=f, tpr=t, score_cutoff=s, auroc_95ci_frozen=leg[m])
                 for k, (f, t, s) in enumerate(zip(fpr, tpr, cut))]
    ax.plot([0, 1], [0, 1], color=INK2, lw=0.8, ls=(0, (2, 2)))
    ax.set(xlim=(-0.01, 1.01), ylim=(-0.01, 1.01), xlabel="1 − specificity", ylabel="Sensitivity", aspect="equal")
    ax.set_title(title(c, pid, y), loc="left")
    ax.legend(loc="upper left", bbox_to_anchor=(-0.02, -0.14), fontsize=7, handlelength=3.2)
fig.text(0.0, -0.06, "Expert masks, first post-treatment examination, frozen predictions. AUROC (95% CI) as reported in "
         "the frozen final evaluation.", fontsize=7, color=INK2)
save(fig, "fig_a_roc")
pd.DataFrame(rows).to_csv(OUT / "fig_a_roc_values.csv", index=False)
print("a. ROC: AUROC from the plotted points = frozen values (all 8)")

# ------------------------------------------------------------------------------------------------ b. calibration (UCSD)
pid, y, _ = COH["External UCSD-PTGBM"]
fig, axs = plt.subplots(1, 4, figsize=(12, 3.6), sharey=True)
rows = []
for ax, m in zip(axs, MODELS):
    T = pd.read_csv(F[f"calibration_deciles_{m}.csv"][0])                 # frozen reliability table, used as is
    ax.plot([0, 1], [0, 1], color=INK2, lw=0.8, ls=(0, (2, 2)))
    ax.plot(T.mean_predicted, T.observed, LS[m], color=COL[m], lw=1.4, marker="o", ms=4.5, mec="white", mew=0.6)
    ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), aspect="equal", xlabel="Mean predicted P(IDH-mutant)")
    ax.set_title(MLAB[m], loc="left")
    rows += [dict(cohort="External UCSD-PTGBM", model=MLAB[m], decile=int(t.decile), n=int(t.n),
                  mean_predicted=t.mean_predicted, observed=t.observed, events=int(t.events),
                  source="frozen final evaluation, reliability table by decile (used as is)") for t in T.itertuples()]
axs[0].set_ylabel("Observed fraction IDH-mutant")
fig.suptitle(title("External UCSD-PTGBM", pid, y).replace("\n", ": "), x=0.0, ha="left", fontsize=9, y=0.97)
fig.text(0.0, -0.04, "Reliability by decile of predicted probability (10 bins), as reported in the frozen final "
         "evaluation. Expert masks, first post-treatment examination. Dotted diagonal: perfect calibration.",
         fontsize=7, color=INK2)
fig.tight_layout()
save(fig, "fig_b_calibration")
pd.DataFrame(rows).to_csv(OUT / "fig_b_calibration_values.csv", index=False)
print("b. calibration: UCSD frozen decile tables only (4 models)")

# ------------------------------------------------------------------------------------------------ c. age by IDH
Ad = pd.read_parquet(F["tables/age_dev.parquet"][0], columns=["scan_id", "age"]).set_index("scan_id").age
FE = pd.read_parquet(F["tables/pyradiomics_dev.parquet"][0], columns=["patient_id", "scan_id", "cohort", "first_exam"])
FE = FE[(FE.cohort == "UCSF-ALPTDG") & FE.first_exam].set_index("patient_id").scan_id
Ah = pd.read_parquet(F["tables/LOCKED_heldout_age.parquet"][0], columns=["scan_id", "age"]).set_index("scan_id").age
Cd = pd.read_csv(F["PHASE_A/conditions.csv"][0], usecols=["base_scan", "condition", "age"])
Cd = Cd[Cd.condition == "expert"].drop_duplicates("base_scan").set_index("base_scan").age
age = {"Development (UCSF-ALPTDG)": (pid_d, yd, {p: Ad.get(FE.get(p)) for p in pid_d}),
       "Held-out UCSF-ALPTDG": (pid_h, yh, {p: Ah.get(exam_h[p]) for p in pid_h}),
       "External UCSD-PTGBM": (pid_u, yu, {p: Cd.get(exam_u[p]) for p in pid_u})}
dif = [p for p in pid_h if not np.isclose(age["Held-out UCSF-ALPTDG"][2][p], Cd.get(exam_h[p]), atol=1e-6)]
print(f"c. held-out age: LOCKED Gate 0 table = Phase A conditions.csv for {len(pid_h) - len(dif)} of {len(pid_h)}")
fig, axs = plt.subplots(1, 3, figsize=(10, 4.2), sharey=True)
rows = []
rng = np.random.default_rng(0)                                                   # horizontal jitter only
for ax, (c, (pid, y, a)) in zip(axs, age.items()):
    vals, nmiss = [], 0
    for cls, lab, col in ((1, "IDH-mutant", "#257de0"), (0, "IDH-wildtype", "#f47230")):
        v = np.array([a[p] for p in pid if y[p] == cls and a[p] is not None and np.isfinite(a[p])], float)
        nmiss += sum(1 for p in pid if y[p] == cls and (a[p] is None or not np.isfinite(a[p])))
        vals.append((lab, col, np.sort(v)))
        rows += [dict(cohort=c, idh_class=lab, age_years=x) for x in np.sort(v)]
    bp = ax.boxplot([v for _, _, v in vals], widths=0.5, showfliers=False, patch_artist=True,
                    medianprops=dict(color=INK, lw=1.4), whiskerprops=dict(color=INK2), capprops=dict(color=INK2))
    for b, (_, col, _) in zip(bp["boxes"], vals):
        b.set(facecolor=col + "33", edgecolor=col, lw=1.2)
    for k, (_, col, v) in enumerate(vals, 1):
        ax.scatter(k + rng.uniform(-0.13, 0.13, len(v)), v, s=9, color=col, alpha=0.75, lw=0.3, edgecolors="white")
    ax.set_xticks([1, 2], [f"{lab}\n(n = {len(v)})" for lab, _, v in vals])
    ax.set_title(c + (f"\nage missing: {nmiss}" if nmiss else ""), loc="left")
    ax.grid(axis="x", visible=False)
axs[0].set_ylabel("Age at the first post-treatment examination (years)")
fig.text(0.0, -0.03, "Box: median and interquartile range; whiskers: most extreme values within 1.5 × IQR; every "
         "patient shown as a dot. Age as used by the frozen models. No test.", fontsize=7, color=INK2)
fig.tight_layout()
save(fig, "fig_c_age_by_idh")
pd.DataFrame(rows).to_csv(OUT / "fig_c_age_by_idh_values.csv", index=False)
print("c. age by IDH: done")

# ------------------------------------------------------------------------------------------------ d. expert vs indep
Q = pd.read_csv(F["PHASE_A/mask_qc.csv"][0], usecols=["qc_pass", "mask"])
print(f"d. QC-failed automatic masks: {int((~Q.qc_pass.astype(bool)).sum())} (none excluded)")
fig, axs = plt.subplots(1, 4, figsize=(13, 3.9))
rows = []
for ax, m in zip(axs, MODELS):
    for c, setname, pid, mk, col in (("Held-out UCSF-ALPTDG", "alptdg_heldout", pid_h, "o", "#257de0"),
                                     ("External UCSD-PTGBM", "ucsd", pid_u, "^", "#f47230")):
        X = P[(P.set == setname) & (P.model == m) & (P.visit == 1) & P.condition.isin(["expert", "indep"])]
        W = X.pivot_table(index="patient_id", columns="condition", values="p").reindex(pid)
        if W.isna().any().any():
            stop(f"{c} {m}: expert or independent-mask prediction missing")
        ax.scatter(W.expert, W.indep, s=14, marker=mk, color=col, alpha=0.8, lw=0.4, edgecolors="white",
                   label=f"{c} ({len(pid)})")
        rows += [dict(cohort=c, model=MLAB[m], p_expert=e, p_independent=i, frozen_threshold=thr[m])
                 for e, i in sorted(zip(W.expert, W.indep))]
    ax.plot([0, 1], [0, 1], color=INK2, lw=0.8, ls=(0, (2, 2)))
    ax.axvline(thr[m], color=INK2, lw=0.9, ls="--")
    ax.axhline(thr[m], color=INK2, lw=0.9, ls="--")
    ax.set(xlim=(-0.02, 1.02), ylim=(-0.02, 1.02), aspect="equal", xlabel="P(IDH-mutant), expert mask")
    ax.set_title(f"{MLAB[m]}\nfrozen threshold {thr[m]:.4f} (dashed)", loc="left", fontsize=8)
axs[0].set_ylabel("P(IDH-mutant), independent automatic mask")
h, lab = axs[0].get_legend_handles_labels()
fig.legend(h, lab, loc="upper left", bbox_to_anchor=(0.0, 0.0), ncol=2, fontsize=7.5, handletextpad=0.3)
fig.text(0.0, -0.09, "One dot per patient, first post-treatment examination, frozen predictions. Dotted diagonal: equal "
         "probability. Age only does not use the mask (dots on the diagonal by construction).", fontsize=7, color=INK2)
fig.tight_layout()
save(fig, "fig_d_expert_vs_independent")
pd.DataFrame(rows).to_csv(OUT / "fig_d_expert_vs_independent_values.csv", index=False)
print("d. expert vs independent: done")

# ------------------------------------------------------------------------------------------------ e. case figure
E = pd.read_csv(F["PHASE_A/mask_components.csv"][0])
Ph = P[(P.visit == 1) & (P.set == "alptdg_heldout") & P.patient_id.isin(pid_h)]
vox = component_voxels(E, Ph)                                                    # frozen (section D)
top = {}
for m in MODELS:
    X = Ph[Ph.model == m]
    base = X[X.condition == "indep"].set_index("base_scan").p
    C = X[X.condition.str.startswith("indep_relabelET_") & X.base_scan.isin(base.index)].copy()
    C["vox"] = [vox.get((s, c), np.nan) for s, c in zip(C.base_scan, C.condition)]
    C["p_before"] = base.loc[C.base_scan].to_numpy()
    C["dp"] = C.p.to_numpy() - C.p_before.to_numpy()
    top[m] = C[C.vox > 200]
A = top["armA"].reindex(top["armA"].dp.abs().sort_values(ascending=False).index).iloc[0]
V = top[VOL].reindex(top[VOL].dp.abs().sort_values(ascending=False).index).iloc[0]
if (A.base_scan, A.condition) != (V.base_scan, V.condition):
    stop("figure e: the largest held-out case differs between RT-Transformer + age and volumes + age")
scan, cond = A.base_scan, A.condition
case = {m: top[m][(top[m].base_scan == scan) & (top[m].condition == cond)].iloc[0] for m in MODELS}
print(f"\ne. case A (held-out UCSF-ALPTDG, independent automatic mask, false ET component {int(A.vox)} voxels): "
      + "; ".join(f"{MLAB[m]} dP {case[m].dp:+.4f}" for m in MODELS))
FS = pd.read_csv(F["final_scans.csv"][0], usecols=["scan_id", "t1c"])
t1name = Path(str(FS[FS.scan_id == scan].t1c.iloc[0])).name
with zipfile.ZipFile(ZIP) as z:
    hits = [n for n in z.namelist() if n.endswith("/" + t1name)]
    if len(hits) != 1:
        stop(f"figure e: {len(hits)} T1c members in the zip")
    raw = z.read(hits[0])                                                        # zipfile checks the CRC-32
import nibabel as nib  # noqa: E402
t1 = nib.Nifti1Image.from_bytes(gzip.decompress(raw))
M = {k: nib.load(SH / "conds" / scan / f"{f}.nii.gz") for k, f in
     (("expert", "expert"), ("indep", "indep"), ("relabel", cond))}
print("   SHA-256 (no frozen checksum list exists for these copies; recorded here):")
print(f"   T1c (zip member, CRC-32 checked) {hashlib.sha256(raw).hexdigest()}")
for k in M:
    print(f"   {k} mask {sha(SH / 'conds' / scan / (('expert' if k == 'expert' else 'indep' if k == 'indep' else cond) + '.nii.gz'))}")
print(f"   masks/indep = conds/indep: {np.array_equal(np.asarray(nib.load(SH / 'masks' / scan / 'indep.nii.gz').dataobj), np.asarray(M['indep'].dataobj))}")
for k, im in M.items():
    if im.shape != t1.shape or not np.allclose(im.affine, t1.affine, atol=1e-3):
        stop(f"figure e: {k} mask not on the T1c grid")
if nib.aff2axcodes(t1.affine) != ("L", "P", "S"):
    stop("figure e: unexpected orientation")
img = np.asarray(t1.dataobj, float)
ex, ind, rel = (np.asarray(M[k].dataobj) for k in ("expert", "indep", "relabel"))
comp = (ind == ET) & (rel != ET)
if int(comp.sum()) != int(A.vox) or int((ind != rel).sum()) != int(A.vox):
    stop("figure e: relabelled voxels differ from the frozen component size")
z_ = int(np.argmax(comp.sum(axis=(0, 1))))
print(f"   relabelled component: {int(comp.sum())} voxels (= frozen count), relabelled to labels "
      f"{sorted(np.unique(rel[comp]).astype(int).tolist())}; axial slice {z_} holds {int(comp[:, :, z_].sum())} of them")
# display: LPS voxel axes -> rows anterior to posterior, columns patient right to left (radiological view)
sl = lambda a: a[:, :, z_].T  # noqa: E731
I, EXs, INs, CPs = sl(img), sl(ex == ET), sl(ind == ET), sl(comp)
nz = I[I > 0]
lo, hi = np.percentile(nz, [0.5, 99.5])
yy_, xx_ = np.where(EXs | INs | CPs)
cy, cx = (yy_.min() + yy_.max()) / 2, (xx_.min() + xx_.max()) / 2
half = max(yy_.max() - yy_.min(), xx_.max() - xx_.min()) / 2 + 14
box = (cx - half, cy - half, 2 * half)
EXC, INC, CPC = "#00b894", "#f2a600", "#ee7fac"
fig, axs = plt.subplots(1, 2, figsize=(9.4, 4.9))
for k, ax in enumerate(axs):
    ax.imshow(I, cmap="gray", vmin=lo, vmax=hi, interpolation="nearest")
    ax.imshow(np.ma.masked_where(~CPs, CPs), cmap=matplotlib.colors.ListedColormap([CPC]), alpha=0.55,
              interpolation="nearest")
    ax.contour(CPs, levels=[0.5], colors=[CPC], linewidths=1.0)
    ax.contour(EXs, levels=[0.5], colors=[EXC], linewidths=1.3, linestyles="solid")
    ax.contour(INs, levels=[0.5], colors=[INC], linewidths=1.3, linestyles="dashed")
    ax.set_xticks([]), ax.set_yticks([]), ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    if k == 0:
        ax.add_patch(Rectangle((box[0], box[1]), box[2], box[2], fill=False, ec="white", lw=0.9, ls=":"))
        for t, (xx, yy, ha, va) in {"R": (0.02, 0.5, "left", "center"), "L": (0.98, 0.5, "right", "center"),
                                    "A": (0.5, 0.98, "center", "top"), "P": (0.5, 0.02, "center", "bottom")}.items():
            ax.text(xx, yy, t, color="white", fontsize=8, ha=ha, va=va, transform=ax.transAxes)
        ax.set_title("Case A: axial T1c (post-contrast), radiological view", loc="left")
    else:
        ax.set_xlim(box[0], box[0] + box[2]), ax.set_ylim(box[1] + box[2], box[1])
        ax.set_title("Zoom (dotted box)", loc="left")
fig.legend(handles=[Line2D([], [], color=EXC, lw=1.5, ls="-", label="Expert ET"),
                    Line2D([], [], color=INC, lw=1.5, ls="--", label="Independent automatic ET"),
                    Patch(facecolor=CPC, edgecolor=CPC, alpha=0.7, label=f"False ET component relabelled "
                                                                         f"({int(A.vox)} voxels in 3D)")],
           loc="upper left", bbox_to_anchor=(0.0, 0.0), ncol=3, fontsize=7.5)
nex = int(EXs.sum())
fig.text(0.0, -0.17, "Case A: held-out UCSF-ALPTDG examination (anonymised), first post-treatment examination; slice "
         "with the largest cross-section of the relabelled component"
         + (" (the expert mask has no ET on this slice)" if nex == 0 else "") + ".\nChange in P(IDH-mutant) after relabelling this "
         f"component (frozen predictions): RT-Transformer + age {case['armA'].dp:+.3f}; Volumes + age "
         f"{case[VOL].dp:+.3f}. Largest change for RT-Transformer + age among the held-out examinations\n(false ET "
         "components > 200 voxels).", fontsize=7, color=INK2)
fig.tight_layout()
save(fig, "fig_e_case_relabelled_component")
pd.DataFrame([dict(case="Case A", cohort="Held-out UCSF-ALPTDG", mask="independent automatic", model=MLAB[m],
                   component_voxels_3d=int(A.vox), p_independent_mask=case[m].p_before,
                   p_after_relabelling=case[m].p, change=case[m].dp) for m in MODELS]
             + [dict(case="Case A", cohort="Held-out UCSF-ALPTDG", mask="display", model="",
                     component_voxels_3d=int(A.vox), p_independent_mask=np.nan, p_after_relabelling=np.nan,
                     change=np.nan, axial_slice=z_, component_voxels_on_slice=int(CPs.sum()),
                     expert_et_voxels_on_slice=int(EXs.sum()), independent_et_voxels_on_slice=int(INs.sum()),
                     display_window_low=lo, display_window_high=hi)]) \
    .to_csv(OUT / "fig_e_case_relabelled_component_values.csv", index=False)
print("e. case figure: done")
print("\nall outputs written")
