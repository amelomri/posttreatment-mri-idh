"""PHASE B (Mac, unblind, ONCE): every analysis of Part 4 of the pre-launch report, from the Phase A outputs and the
frozen models, thresholds and second-stage models. Labels are read here for the first time. No re-run, no threshold or
model change. Writes REPORT_FINAL.md (appendix: the operational specifications of 10 and 11 Dec and the frozen
implementation addendum of 11 Dec, word for word, SHA-256 checked before the once-only marker) and one CSV
per analysis. Gate 0 environment (~/venvs/gate0: scikit-learn 1.5.2, the version of the frozen joblibs).

  ~/venvs/gate0/bin/python -I phase_b.py --phase-a <PHASE_A folder> --out <empty folder>
  rehearsal (development stand-ins; nothing held-out is read): --rehearsal <rehearsal_inputs.json>

Rows (Part 4): 1 primary; 2 formal comparison (Holm family of 1); 3 other models; 3b multi-task; 4 measured labels
only; 5 3-class; 6 RQ2; 7 strata; 8 RQ1; 9 pairs; 10 PDGM 1p/19q; 11 section C; 12 attributable effects; 13 strict
clean; 14 external check; 15 E and K-c. QC rule: addendum item 1 (exclusion per mask source, sensitivity with the
failed masks included)."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phaseb_lib import (AGE, B, DEEP, LABEL, MT, RAD, SEED, VOL, S, calibration, classify, e_kc, fci, f3, holm,  # noqa
                        md_models, md_paired, md_rq2, model_row, paired_row, rq2_rows, section_C, section_D,
                        three_class)

H = Path.home()
G0RUN = H / "paper2_gate0_lambda/gate0v6_20261129_1213"
SPLIT = G0RUN / "outputs/split/v2"
TABLES = G0RUN / "outputs/tables"
FINAL6 = H / "paper2_stage6_results/FINAL/final_models"
THRF = H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json"
THR_SHA = "731286b4"
SECOND = H / "paper2_final_prelaunch/second_stage/frozen_20261210"
BUNDLE = H / "paper2_final_bundle/inputs"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213"
SPECS = [H / "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_2026-12-10.md",
         H / "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_SUPPLEMENT_2026-12-11.md"]
ADDENDUM = H / "paper2_final_prelaunch/IMPLEMENTATION_ADDENDUM_2026-12-11.md"            # frozen 11 Dec 2026 13:05
ADDENDUM_SHA = "6ab0d187152b20458a2cba276cd2694fe68bee54fa117e9e7550334bcf321926"        # DECISIONS_LOG.md, final lock
APPENDIX = SPECS + [ADDENDUM]                                                            # word for word in REPORT_FINAL
LOG =H / "paper2_radiogenomics/DECISIONS_LOG.md"
ONCE = H / "paper2_final_results/PHASE_B_STARTED"
RERUN = H / "paper2_final_results/PHASE_B_RERUN_STARTED"          # the one documented re-run after a crash (19 Dec 2026)
G0_SEED = 0                        # rows 8 and 10: Gate 0 bootstrap (g0.stats.boot_idx), Gate 0 seed (gate0.yaml seed: 0)
TSS_CUT = 729.5631944444467        # development median of time since surgery (second_stage_models.json; "730")
PDGM_THR = {AGE: 0.522, RAD: 0.121}
SECTION_C_MODELS = ["armA", RAD, VOL, "armC", "robust"]
D_MODELS = ["armA", "robust", RAD]


def sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def g0():
    os.environ.setdefault("G0_RUN", str(G0RUN))
    os.environ.setdefault("G0_BASE", str(H / "paper2_gate0_lambda"))
    from g0 import gate0 as G
    return G


# ------------------------------------------------------------------------------------------------ inputs
def frozen_thresholds():
    if not sha(THRF).startswith(THR_SHA):
        sys.exit("final_thresholds_deterministic.json differs from the frozen file")
    T = json.loads(THRF.read_text())
    T = T.get("thresholds", T)
    out = {}
    for k, v in T.items():
        out[k] = float(v["threshold"] if isinstance(v, dict) else v)
    return out


def labels_heldout(I):
    """held-out ALPTDG and PDGM: IDH, 1p/19q, provenance (Gate 0 g0.tables rule); UCSD: frozen Appendix B"""
    if I.get("labels_csv"):                                        # rehearsal: development labels
        L = pd.read_csv(I["labels_csv"])
        return L
    from g0.tables import sources
    pat = pd.read_csv(SPLIT / "patients.csv")
    man = pd.read_csv(SPLIT / "manifest.csv", dtype={"patient_key": str})
    src = man.apply(lambda r: sources(r.diagnosis, r.idh_raw, r.codel_raw), axis=1, result_type="expand")
    man[["idh_src", "cod_src"]] = src
    prov = man.groupby("patient_id").agg(
        idh_provenance=("idh_src", lambda s: "measured" if (s == "measured").any() else ("inferred" if (s == "inferred").any() else "missing")),
        codel_provenance=("cod_src", lambda s: "measured" if (s == "measured").any() else ("inferred" if (s == "inferred").any() else "missing")))
    L = pat[pat.split == "heldout"][["patient_id", "cohorts", "cohort_group", "idh", "codel"]].merge(
        prov, left_on="patient_id", right_index=True, how="left")
    U = pd.read_csv(APPB / "ucsd_patients_appendix_b.csv", usecols=["patient_id", "idh", "idh_src", "codel", "cod_src"])
    U = U.rename(columns={"idh_src": "idh_provenance", "cod_src": "codel_provenance"}).assign(cohorts="UCSD-PTGBM",
                                                                                               cohort_group="UCSD")
    L = pd.concat([L, U], ignore_index=True)
    L["idh_binary"] = np.where(L.idh == "mutant", 1, np.where(L.idh == "wildtype", 0, -1))
    return L


def locked(I):
    """held-out Gate 0 tables (rehearsal: the development tables)"""
    names = I.get("locked") or {n: f"LOCKED_heldout_{n}" for n in ("pyradiomics", "volumetric", "age", "strata")}
    return {k: pd.read_parquet(TABLES / f"{v}.parquet") for k, v in
            dict(rad=names["pyradiomics"], vol=names["volumetric"], age=names["age"], strata=names["strata"]).items()}


def frozen_model(m):
    import joblib
    return joblib.load(FINAL6 / f"{m}.joblib")


def rad_predict(G, est, m, Xr, Xv, age):
    sp = G.specs(G.ALP)[m]
    return est.predict_proba(G.matrix(sp, Xr, Xv, age, None, 0))[:, 1]


# ------------------------------------------------------------------------------------------------ predictions
def deep_table(PA):
    """mean P over the 15 fold models of each final model, per condition (rule B)"""
    D = pd.read_csv(PA / "deep_predictions.csv")
    g = D.groupby(["variant", "scan_id"])
    n = g.size()
    want = 15
    bad = n[n != want]
    if len(bad):
        sys.exit(f"{len(bad)} model x condition cells without 15 fold-model predictions: stopped")
    M = g[["p_mut", "p0", "p1", "p2"]].mean().reset_index()
    meta = D.drop_duplicates("scan_id")[["scan_id", "base_scan", "condition", "patient_id", "set", "visit",
                                         "mask_source"]]
    M = M.merge(meta, on="scan_id").rename(columns={"variant": "model", "p_mut": "p"})
    M["fold"] = 0
    return M


def radiomics_table(G, PA, Lk, C):
    """frozen radiomics + age and volumes + age (and age only) on every condition: the expert condition of the held-out
    ALPTDG examinations from the LOCKED Gate 0 tables, every other condition from Phase A (same Gate 0 code)"""
    R = pd.read_csv(PA / "radiomics_conditions.csv")
    V = pd.read_csv(PA / "volumetric_conditions.csv")
    radcols = [c for c in Lk["rad"].columns if "__" in c]
    volcols = [c for c in Lk["vol"].columns if c not in G.META]
    ages = pd.read_csv(PA / "conditions.csv")[["scan_id", "age"]] if "age" in C else None
    out = []
    # Phase A features (conditions)
    if len(R):
        F = R.set_index("scan_id").reindex(columns=radcols)
        W = V.set_index("scan_id").reindex(index=F.index, columns=volcols)
        cc = C.set_index("scan_id").loc[F.index]
        Xr, Xv, ag = F.to_numpy(float), W.to_numpy(float), cc.age.to_numpy(float)
        for m in (RAD, VOL, AGE):
            p = rad_predict(G, frozen_model(m), m, Xr, Xv, ag)
            out.append(cc.reset_index()[["scan_id", "base_scan", "condition", "patient_id", "set", "visit"]]
                       .assign(model=m, p=p))
    # LOCKED (expert condition of the held-out ALPTDG examinations)
    E = C[(C.set == "alptdg_heldout") & (C.condition == "expert")]
    T = dict(rad=Lk["rad"], vol=Lk["vol"], age=Lk["age"])
    Xr, Xv, ag = G.features(E.base_scan, T, radcols, volcols)
    for m in (RAD, VOL, AGE):
        out.append(E[["scan_id", "base_scan", "condition", "patient_id", "set", "visit"]].assign(
            model=m, p=rad_predict(G, frozen_model(m), m, Xr, Xv, ag)))
    P = pd.concat(out, ignore_index=True)
    P["fold"] = 0
    return P, radcols, volcols


# ------------------------------------------------------------------------------------------------ analyses
def primary_block(P, y, thr, prov, measured_only=False):
    """rows 1-3b (and 4 with measured_only): ALPTDG held-out, visit 1, expert condition"""
    X = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)]
    pid = sorted(set(X.patient_id) & {p for p, v in y.items() if v in (0, 1)})
    if measured_only:
        pid = [p for p in pid if prov.get(p) == "measured"]
    yy = np.array([y[p] for p in pid])
    idx = S.boot_idx(yy, B, SEED)
    W = X.pivot_table(index="patient_id", columns="model", values="p").loc[pid]
    rows = []
    for m in ["armA", RAD, VOL, AGE, "armC", "robust", "imaging_only", MT]:
        if m in W:
            rows.append(model_row(m, yy, W[m].to_numpy(), classify(W[m].to_numpy(), thr.get(m, 0.5)), idx)
                        if m != MT else dict(model=m, n=len(yy), n_mut=int(yy.sum()), n_wt=int((yy == 0).sum()),
                                             auc=S.auc_ci(yy, W[m].to_numpy(), idx)))
    formal = paired_row(RAD, "armA", yy, W["armA"].to_numpy(), W[RAD].to_numpy(), idx)
    formal = dict(formal, model="armA", ref=RAD)
    others = [paired_row(m, "armA", yy, W[m].to_numpy(), W["armA"].to_numpy(), idx)
              for m in [VOL, AGE, "armC", "robust", "imaging_only", MT] if m in W]
    return dict(n=len(pid), rows=rows, formal=formal, others=others, W=W, y=yy, pid=pid)


def md_primary(R, title):
    md = [f"## {title}", "", f"Patients: {R['n']} (IDH-mutant {int(R['y'].sum())}). AUROC: patient bootstrap 95% CI "
          "(2,000, stratified by IDH, seed 2026); sensitivity and specificity at the frozen thresholds.", ""]
    md += md_models([r for r in R["rows"] if r["model"] != MT])
    mt = [r for r in R["rows"] if r["model"] == MT]
    if mt:
        md += ["", f"Multi-task model (secondary comparator, AUROC only; not in the Holm family): "
                   f"{fci(mt[0]['auc'])}"]
    hp = holm([R["formal"]["delong"]])[0]
    md += ["", "**Formal comparison (Holm family of 1 member: arm A vs radiomics+age__nested; Holm p = DeLong p):**", ""]
    md += md_paired([R["formal"]], holm=hp)
    md += ["", "Other models vs arm A (descriptive):", ""] + md_paired(R["others"])
    return md + [""]


def strata_block(P, y, thr, st):
    """row 7: time since surgery <= / > 729.56 days (visit-1 examination)"""
    X = P[(P.set == "alptdg_heldout") & (P.condition == "expert")]
    W1 = X[X.visit == 1].pivot_table(index="patient_id", columns="model", values="p")
    tss = X[X.visit == 1].drop_duplicates("patient_id").set_index("patient_id").base_scan.map(st)
    md = ["## 7. Time-since-surgery strata (descriptive; Gates 1-2 addendum item 3)", "",
          f"Cut: the development median, {TSS_CUT:.2f} days (\"730\" in the frozen text). Patients without a value: "
          f"{int(tss.isna().sum())} (not in either stratum).", ""]
    for nm, sel in (("<= 729.56 days", tss <= TSS_CUT), ("> 729.56 days", tss > TSS_CUT)):
        pid = sorted(p for p in sel[sel].index if y.get(p) in (0, 1))
        yy = np.array([y[p] for p in pid])
        md += [f"### Stratum {nm}: {len(pid)} patients ({int(yy.sum())} IDH-mutant / {int((yy == 0).sum())} wildtype)", ""]
        if len(set(yy)) < 2:
            md += ["One IDH class only: no AUROC.", ""]
            continue
        idx = S.boot_idx(yy, B, SEED)
        md += ["| model | AUROC (95% CI) | difference vs arm A (95% CI) | DeLong p |", "|---|---|---|---|"]
        for m in ("armA", RAD, VOL):
            p = W1.loc[pid, m].to_numpy()
            if m == "armA":
                md.append(f"| {LABEL[m]} | {fci(S.auc_ci(yy, p, idx))} | | |")
            else:
                a = W1.loc[pid, "armA"].to_numpy()
                md.append(f"| {LABEL[m]} | {fci(S.auc_ci(yy, p, idx))} | {fci(S.auc_diff_ci(yy, a, p, idx))} "
                          f"(arm A minus) | {f3(S.delong(yy, a, p), 4)} |")
        Wv = X[X.patient_id.isin(pid)][["model", "patient_id", "visit", "p"]].assign(fold=0)
        md += [""] + md_rq2(rq2_rows(Wv, y, thr, ["armA", "armC"])) + [""]
    return md


def pairs_block(P, G, Lk_pdgm, Lk_alp, radcols, volcols, pdgm_rad, thr):
    """row 9: the 12 held-out pairs: arm A on both examinations (15-model mean); PDGM radiomics + age refit applied to
    both (sensitivity, threshold 0.121). Within-patient change, descriptive."""
    pre = P[(P.set == "pdgm_pair") & (P.condition == "expert") & (P.model == "armA")].set_index("patient_id")
    post = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1) & (P.model == "armA")] \
        .set_index("patient_id")
    pid = sorted(pre.index)
    rows = []
    Tp = dict(rad=Lk_pdgm["rad"], vol=Lk_pdgm["vol"], age=Lk_pdgm["age"])
    Ta = dict(rad=Lk_alp["rad"], vol=Lk_alp["vol"], age=Lk_alp["age"])
    sp = G.specs(G.PDGM)[RAD]
    Xr, Xv, ag = G.features(pre.loc[pid, "base_scan"], Tp, radcols, volcols)
    pp = pdgm_rad.predict_proba(G.matrix(sp, Xr, Xv, ag, None, 0))[:, 1]
    Xr, Xv, ag = G.features(post.loc[pid, "base_scan"], Ta, radcols, volcols)
    pa = pdgm_rad.predict_proba(G.matrix(sp, Xr, Xv, ag, None, 0))[:, 1]
    for i, p in enumerate(pid):
        rows.append(dict(patient_id=p, armA_pre=pre.loc[p, "p"], armA_post=post.loc[p, "p"],
                         pdgm_rad_pre=pp[i], pdgm_rad_post=pa[i]))
    T = pd.DataFrame(rows)
    T["armA_change"] = T.armA_post - T.armA_pre
    T["pdgm_rad_change"] = T.pdgm_rad_post - T.pdgm_rad_pre
    T["armA_crossing"] = classify(T.armA_pre, thr["armA"]) != classify(T.armA_post, thr["armA"])
    T["pdgm_rad_crossing"] = classify(T.pdgm_rad_pre, PDGM_THR[RAD]) != classify(T.pdgm_rad_post, PDGM_THR[RAD])
    return T


def once_only(PA, rerun=None):
    """the real run: PHASE_A must be the folder recorded by A4 in DECISIONS_LOG.md (checksums verified again), and
    Phase B starts once only (a marker is written before any label is read; it is never removed by this code).
    rerun (--rerun-after-crash <SHA-256 of PHASE_B_STARTED>): the one documented re-run after a crash. It needs the
    first marker unchanged, the same PHASE_A, and the approval line "Phase B re-run approved: marker <SHA-256>" in
    DECISIONS_LOG.md; it writes its own once-only marker (PHASE_B_RERUN_STARTED) and leaves the first marker as is."""
    if ONCE.exists() and not rerun:
        sys.exit(f"Phase B was already started once ({ONCE.read_text().strip()}): no re-run. STOP and ask.")
    if rerun:
        if not ONCE.exists() or sha(ONCE) != rerun:
            sys.exit("--rerun-after-crash: PHASE_B_STARTED is missing or its SHA-256 differs: Phase B refused")
        if RERUN.exists():
            sys.exit(f"The re-run was already started once ({RERUN.read_text().strip()}): no further re-run. STOP and ask.")
        if f"Phase B re-run approved: marker {rerun}" not in LOG.read_text():
            sys.exit("DECISIONS_LOG.md has no approval line for this re-run: Phase B refused")
    bad = [f for h, f in (ln.split(None, 1) for ln in (PA / "SHA256SUMS").read_text().splitlines())
           if sha(PA / f.strip()) != h]
    if bad or not (PA / "DONE").exists():
        sys.exit(f"PHASE_A differs from its SHA256SUMS ({bad[:3]}) or is not finished: Phase B refused")
    s = sha(PA / "SHA256SUMS")
    if "A4 record of run" not in LOG.read_text() or s not in LOG.read_text():
        sys.exit("DECISIONS_LOG.md has no A4 record of this PHASE_A folder (a4_record.py): Phase B refused")
    if rerun:
        if ONCE.read_text().split()[2:] != [str(PA), "PHASE_A", "SHA256SUMS", s]:
            sys.exit("--rerun-after-crash: PHASE_A differs from the folder of the first start: Phase B refused")
        RERUN.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {PA} PHASE_A SHA256SUMS {s} re-run after crash; "
                         f"first marker {rerun}\n")
        return
    ONCE.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {PA} PHASE_A SHA256SUMS {s}\n")


def run(a):
    t0 = time.time()
    I = json.loads(Path(a.rehearsal).read_text()) if a.rehearsal else {}
    PA = Path(I.get("phase_a") or a.phase_a)
    out = Path(a.out)
    # before the once-only marker: the frozen implementation addendum (its SHA-256; in the real run, also the final lock)
    if not ADDENDUM.exists() or sha(ADDENDUM) != ADDENDUM_SHA:
        sys.exit(f"{ADDENDUM.name} missing or differs from its frozen SHA-256 {ADDENDUM_SHA[:8]}: Phase B refused")
    if not a.rehearsal and json.loads((BUNDLE / "final_lock.json").read_text()).get("addendum_sha256") != ADDENDUM_SHA:
        sys.exit("final_lock.json does not hold the frozen implementation addendum: Phase B refused")
    if not a.rehearsal and out.exists():
        sys.exit(f"{out} already exists: Phase B refused (a new, empty output folder is required)")
    if not a.rehearsal:
        once_only(PA, a.rerun_after_crash)
    out.mkdir(parents=True, exist_ok=bool(a.rehearsal))
    G = g0()
    thr = frozen_thresholds()
    thr = {"armA": thr["armA"], "armC": thr["armC"], "robust": thr["robust"], "imaging_only": thr["imaging_only"],
           RAD: thr[RAD], VOL: thr[VOL], AGE: thr[AGE]} if "armA" in thr else thr
    L = labels_heldout(I)
    y = {r.patient_id: int(r.idh_binary) for r in L.itertuples() if r.idh_binary in (0, 1)}
    prov = dict(zip(L.patient_id, L.idh_provenance))
    Lk = locked(I)
    C = pd.read_csv(PA / "conditions.csv")
    Dp = deep_table(PA)
    Rp, radcols, volcols = radiomics_table(G, PA, Lk, C)
    P = pd.concat([Dp, Rp], ignore_index=True)
    P.to_csv(out / "predictions_all_conditions.csv", index=False)
    md = [f"# REPORT_FINAL: final held-out and external evaluation (Phase B, {time.strftime('%Y-%m-%d %H:%M')})", ""]
    if a.rehearsal:
        md += ["**REHEARSAL ON DEVELOPMENT STAND-IN DATA: no number in this file has any meaning (code test only).**", ""]
    md += [f"Phase A folder: {PA} (SHA256SUMS {sha(PA / 'SHA256SUMS') if (PA / 'SHA256SUMS').exists() else 'n/a'}). "
           f"Frozen thresholds {sha(THRF)[:16]}…: " + ", ".join(f"{LABEL.get(k, k)} {v:.4f}" for k, v in thr.items()), ""]
    # ---- QC (addendum item 1)
    Q = pd.read_csv(PA / "mask_qc.csv") if (PA / "mask_qc.csv").exists() else pd.DataFrame()
    qfail = {(r.scan_id, "auto" if r.mask == "auto" else "indep") for r in Q.itertuples() if not bool(r.qc_pass)} \
        if len(Q) else set()
    md += ["## QC of the automatic masks (addendum item 1)", "",
           f"Failed masks: {len(qfail)}: " + (", ".join(f"{s} ({m})" for s, m in sorted(qfail)) or "none"), ""]
    # ---- numerical floor (amendment B, repeatability check; as reported for the development passes)
    Fl = pd.read_csv(PA / "deep_floor.csv")
    fl = float(Fl.abs_diff.max())
    md += ["## Repeatability check and numerical floor (amendment B)", "",
           f"Repeated pass: every fold model re-scored 12 of its conditions (seeded draw, seed 2026) in reverse order: "
           f"{len(Fl)} repeats ({Fl.groupby(['variant', 'fold', 'seed']).ngroups} fold models), maximum |difference| "
           f"{fl:.3g} (stop limit 0.01; expected 0, as in the development passes: 1,440 repeats, maximum 0; also in "
           f"the A4 record), 95th percentile {float(Fl.abs_diff.quantile(0.95)):.3g}; numerical floor = {fl:.3g}. Effects with "
           "an absolute value below the floor are reported as \"below the numerical resolution\".", ""]
    # ---- rows 1-3b, 4
    R = primary_block(P, y, thr, prov)
    md += md_primary(R, "1-3b. Primary endpoint, formal comparison, other models, multi-task (held-out UCSF-ALPTDG, "
                        "first post-treatment examination, expert masks)")
    pd.DataFrame([dict(model=r["model"], auc=r["auc"][0], lo=r["auc"][1], hi=r["auc"][2]) for r in R["rows"]]) \
        .to_csv(out / "primary.csv", index=False)
    R4 = primary_block(P, y, thr, prov, measured_only=True)
    md += md_primary(R4, "4. Measured labels only (rows 1-3b)")
    # ---- row 5
    lab = L.set_index("patient_id")
    cls = {p: (0 if lab.loc[p, "idh"] == "wildtype" else 1 if lab.loc[p, "codel"] == "intact" else
               2 if lab.loc[p, "codel"] == "codeleted" else -1) for p in R["pid"]}
    X = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1) & (P.model == "armA")]
    md += ["## 5. 3-class WHO 2021 subtype, arm A 3-class head (descriptive)", ""]
    md += three_class(cls, {"armA": X.set_index("patient_id")[["p0", "p1", "p2"]]}, ["armA"]) + [""]
    # ---- row 6
    Wv = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & P.visit.isin([1, 2]) &
           P.patient_id.isin(R["pid"])][["model", "patient_id", "visit", "p", "fold"]]
    md += ["## 6. RQ2: agreement across the two post-treatment examinations (descriptive)", ""] + \
        md_rq2(rq2_rows(Wv, y, thr, ["armA", "armC"])) + [""]
    # ---- row 7
    st = dict(zip(Lk["strata"].scan_id, Lk["strata"].since_surgery_days))
    md += strata_block(P, y, thr, st)
    # ---- rows 8-10 (PDGM): refits on the PDGM development patients, Gate 0 code / selection / seed
    md += rq1_pairs_codel(G, P, Lk, L, y, R, thr, radcols, volcols, out, I)
    # ---- rows 11-13: section C per cohort and mask source; QC exclusion and sensitivity
    E = pd.read_csv(PA / "mask_components.csv")
    md += ["## 11. Section C: accuracy vs robustness (descriptive), per cohort and mask source", ""]
    ucsd_an = analysed_ucsd(L)
    for cohort, sel in (("held-out UCSF-ALPTDG", P.set == "alptdg_heldout"), ("UCSD-PTGBM", P.set == "ucsd"),
                        ("pooled (secondary)", P.set.isin(["alptdg_heldout", "ucsd"]))):
        Pc = P[sel]
        if cohort != "held-out UCSF-ALPTDG":
            Pc = Pc[(Pc.set != "ucsd") | Pc.patient_id.isin(ucsd_an)]
        for qc_mode in ("main (QC-failed masks excluded, addendum item 1)",
                        "sensitivity (QC-failed masks included, as produced)"):
            mdc, keep = section_C(qc_filter(Pc, qfail, qc_mode), y, thr, ["auto", "indep"], SECTION_C_MODELS,
                                  f"{cohort}, {qc_mode}", min_patients=3)
            md += mdc
        md += ["#### 12. Attributable effects (exploratory)", ""]
        md += section_D(qc_filter(Pc, qfail, "main"), E, y, thr, D_MODELS, f"{cohort}: false vs missed ET by "
                        "component volume (QC-failed masks excluded)")
    # ---- row 13 strict clean
    md += strict_clean_block(P, y, thr, out, I)
    # ---- row 14 external
    md += external_block(P, y, thr, ucsd_an, prov, out)
    # ---- row 15
    md += e_kc_block(P, y, Lk, R, out)
    md += ["", "---", "", "# Appendix: operational specifications and implementation addendum (word for word)", ""]
    for f in APPENDIX:
        md += [f"<!-- {f.name} SHA-256 {sha(f)} -->", f.read_text(), ""]
    (out / "REPORT_FINAL.md").write_text("\n".join(md))
    print(f"REPORT_FINAL.md written ({time.time() - t0:.0f} s)")


def qc_filter(P, qfail, mode):
    """main analysis: an examination whose automatic mask of one source failed QC is removed from that source's
    analyses in both conditions (expert row kept for the other source and for the expert-mask analyses)"""
    if not qfail or not str(mode).startswith("main"):
        return P
    P = P.copy()
    for s, m in qfail:
        hit = (P.base_scan == s) & (P.condition.str.startswith(m) if m == "indep" else
                                    ~P.condition.str.startswith("indep") & (P.condition != "expert"))
        P = P[~hit]
    # the pairing in section_C uses expert and automatic rows of the same patient: a patient without the automatic
    # row of a source drops out of that source's comparison automatically
    return P


def analysed_ucsd(L):
    U = L[L.cohorts == "UCSD-PTGBM"]
    U = U[U.idh_binary.isin([0, 1]) & (U.idh_provenance == "measured") & (U.patient_id != "PID1440")]
    return set(U.patient_id)


def codel_oof(G, T, fold_of, D, cohort, seed):
    """exploratory 1p/19q, Gate 0 code path (g0.gate0: codel_population, run_models, evaluate): out of fold within
    the IDH-mutant patients of D with known 1p/19q; bootstrap 2000 stratified, the given seed. Rehearsal part 1 runs
    it on UCSF-ALPTDG with the Gate 0 seed and must reproduce Gate 0 REPORT_2."""
    from g0 import stats as GS
    rc = [c for c in T["rad"].columns if "__" in c]
    vc = [c for c in T["vol"].columns if c not in G.META]
    Dc, yc, provc = G.codel_population("true", D)
    stable = G.icc_sets(T, fold_of, rc, G.G["icc_threshold"])
    Xc = G.features(Dc.scan_id, T, rc, vc)
    mc = {k: G.specs(G.ALP)[k] for k in G.G["exploratory_codel"]["models"]}
    oc, _, _, _, _, _ = G.run_models(Dc, Xc, yc, stable, mc, 1, G.G["seed"])
    return Dc, yc, Xc, G.evaluate(Dc, yc, oc, mc, GS.boot_idx(len(yc), B, seed, yc), cohort)


def rq1_pairs_codel(G, P, Lk, L, y, R, thr, radcols, volcols, out, I):
    from g0.models import _search
    md = ["## 8. RQ1: PDGM pre-operative vs ALPTDG post-treatment (secondary, descriptive)", ""]
    T, fold_of, checks, split_sha, man = G.load(TABLES, SPLIT)
    DP = G.cohort_data(G.PDGM, T, fold_of)
    rc = [c for c in T["rad"].columns if "__" in c]
    vc = [c for c in T["vol"].columns if c not in G.META]
    Xr, Xv, ag = G.features(DP.scan_id, T, rc, vc)
    yP = DP.idh_binary.to_numpy()
    refits = {}
    for m in (AGE, RAD):
        sp = G.specs(G.PDGM)[m]
        gs = _search(sp["learner"], G.matrix(sp, Xr, Xv, ag, None, 0), yP, G.G["seed"], G.G["inner_cv_folds"],
                     G.G["tabpfn_max_features"], G.G["tabpfn_device"])
        refits[m] = gs.best_estimator_
    md += [f"PDGM refits on {len(DP)} development patients ({int(yP.sum())} IDH-mutant), Gate 0 code, selection (inner "
           "3-fold CV) and seed.", ""]
    # held-out PDGM (LOCKED tables): first examination
    Lr = Lk["rad"]
    if not {"cohort", "first_exam"} <= set(Lr.columns):
        sys.exit("pyradiomics table without cohort / first_exam columns: stopped")
    hp = Lr[(Lr.cohort == G.PDGM) & Lr.patient_id.isin(y) & Lr.first_exam.astype(bool)]
    hp = hp.drop_duplicates("patient_id")
    Tl = dict(rad=Lk["rad"], vol=Lk["vol"], age=Lk["age"])
    Xr2, Xv2, ag2 = G.features(hp.scan_id, Tl, rc, vc)
    yH = np.array([y[p] for p in hp.patient_id])
    oP = {m: pd.Series(refits[m].predict_proba(G.matrix(G.specs(G.PDGM)[m], Xr2, Xv2, ag2, None, 0))[:, 1])
          for m in (AGE, RAD)}
    from g0 import stats as GS
    idx = GS.boot_idx(len(yH), B, G0_SEED, yH)          # rows 8 and 10: Gate 0 bootstrap and seed (decision, 11 Dec)
    rows = [model_row(m, yH, oP[m].to_numpy(), classify(oP[m].to_numpy(), PDGM_THR[m]), idx) for m in (AGE, RAD)]
    md += [f"PDGM held-out: {len(yH)} patients ({int(yH.sum())} IDH-mutant); thresholds: Gate 0 pooled out-of-fold "
           f"Youden (age 0.522, radiomics + age 0.121). 95% CIs of rows 8 and 10: Gate 0 bootstrap (2,000 patient "
           f"resamples, resamples without both classes redrawn), Gate 0 seed {G0_SEED} (decision of 11 Dec 2026); every "
           "other row: 2,000 resamples stratified by IDH, seed 2026.", ""] + md_models(rows)
    DA = pd.DataFrame(dict(patient_id=R["pid"]))
    oA = {m: pd.Series(R["W"][m].to_numpy()) for m in (AGE, RAD)}
    DPh = pd.DataFrame(dict(patient_id=hp.patient_id.to_numpy()))
    R1 = G.rq1(DA, R["y"], oA, DPh, yH, oP, [AGE, RAD], B, G0_SEED)
    R1.to_csv(out / "rq1.csv", index=False)
    md += ["", "AUROC PDGM held-out minus AUROC ALPTDG held-out (frozen ALPTDG refits; joint bootstrap over the patients "
               "of both cohorts, a shared patient is one unit; Gate 0 g0.gate0.rq1):", "",
           "| model | AUROC PDGM | AUROC ALPTDG | difference (95% CI) |", "|---|---|---|---|"]
    md += [f"| {LABEL[r.model]} | {f3(r.auc_pdgm)} | {f3(r.auc_alptdg)} | {f3(r.diff_pdgm_minus_alptdg)} "
           f"({f3(r.ci_low)} to {f3(r.ci_high)}) |" for r in R1.itertuples()]
    # ---- 9 pairs
    Lkp = dict(rad=Lk["rad"], vol=Lk["vol"], age=Lk["age"])
    Tp = pairs_block(P, G, Lkp, Lkp, rc, vc, refits[RAD], thr)
    Tp["idh"] = Tp.patient_id.map(y)
    Tp.to_csv(out / "pairs_heldout.csv", index=False)
    md += ["", "## 9. The 12 held-out pre/post pairs (descriptive)", "",
           "Arm A (15-model mean, rule B) on both examinations (the cavity region is absent on the pre-operative "
           "mask); sensitivity: the PDGM radiomics + age refit on both examinations (threshold 0.121).", "",
           "| classifier | pairs | mean pre | mean post | mean change (post - pre) | mean abs change | threshold "
           "crossings |", "|---|---|---|---|---|---|---|"]
    for nm, a_, b_, cr in (("arm A", "armA_pre", "armA_post", "armA_crossing"),
                           ("PDGM radiomics + age (sensitivity)", "pdgm_rad_pre", "pdgm_rad_post", "pdgm_rad_crossing")):
        d = Tp[b_] - Tp[a_]
        md.append(f"| {nm} | {len(Tp)} | {f3(Tp[a_].mean())} | {f3(Tp[b_].mean())} | {f3(d.mean())} | "
                  f"{f3(d.abs().mean())} | {int(Tp[cr].sum())} |")
    # ---- 10 PDGM 1p/19q
    md += ["", "## 10. PDGM 1p/19q (exploratory)", ""]
    Dc, yc, Xc, CE = codel_oof(G, T, fold_of, DP, G.PDGM, G0_SEED)
    md += [f"Development, out of fold: {len(yc)} IDH-mutant PDGM patients with known 1p/19q ({int(yc.sum())} "
           "codeleted).", "", "| model | AUROC (95% CI) |", "|---|---|"]
    md += [f"| {LABEL.get(r.model, r.model)} | {f3(r.auc)} ({f3(r.ci_low)} to {f3(r.ci_high)}) |" for r in CE.itertuples()]
    sp = G.specs(G.ALP)[RAD]
    est = _search(sp["learner"], G.matrix(sp, *Xc, None, 0), yc, G.G["seed"], G.G["inner_cv_folds"],
                  G.G["tabpfn_max_features"], G.G["tabpfn_device"]).best_estimator_
    lab = L.set_index("patient_id")
    # supplement item 2: computed for every PDGM held-out patient (first examination; no label used), then only the
    # IDH-mutant patients are listed
    ha = Lr[(Lr.cohort == G.PDGM) & Lr.first_exam.astype(bool)].drop_duplicates("patient_id")
    Xr3, Xv3, ag3 = G.features(ha.scan_id, Tl, rc, vc)
    PA_ = pd.DataFrame(dict(patient_id=ha.patient_id.to_numpy(),
                            p_codeleted=est.predict_proba(G.matrix(sp, Xr3, Xv3, ag3, None, 0))[:, 1]))
    PA_.to_csv(out / "pdgm_codel_heldout_probabilities_all.csv", index=False)
    hm = PA_[PA_.patient_id.map(lambda p: lab.loc[p, "idh"] == "mutant" if p in lab.index else False)]
    md += ["", f"P(codeleted) computed for all {len(PA_)} PDGM held-out patients (pdgm_codel_heldout_probabilities_all"
               ".csv); listed below for the IDH-mutant patients only."]
    if len(hm):
        LT = hm.assign(codel=[lab.loc[p, "codel"] for p in hm.patient_id]).reset_index(drop=True)
        LT.to_csv(out / "pdgm_codel_heldout_probabilities.csv", index=False)
        md += ["", f"Held-out IDH-mutant PDGM patients ({len(LT)}): nested refit on all {len(yc)} development patients; "
                   "probabilities listed only (no AUROC):", "", "| patient | P(codeleted) | 1p/19q |", "|---|---|---|"]
        md += [f"| {r.patient_id} | {f3(r.p_codeleted)} | {r.codel} |" for r in LT.itertuples()]
    return md + [""]


def final_scans(I):
    """the frozen bundle's final_scans.csv (SHA-256 as recorded in SHA256SUMS_inputs); rehearsal: the stand-in"""
    if I.get("final_scans"):
        return pd.read_csv(I["final_scans"])
    f = BUNDLE / "final_scans.csv"
    rec = {ln.split()[1]: ln.split()[0] for ln in (BUNDLE / "SHA256SUMS_inputs").read_text().splitlines() if ln.strip()}
    if sha(f) != rec.get("final_scans.csv"):
        sys.exit("final_scans.csv differs from SHA256SUMS_inputs: stopped")
    return pd.read_csv(f)


def strict_clean_block(P, y, thr, out, I):
    md = ["## 13. Strict clean set (descriptive)", ""]
    S_ = final_scans(I)
    sc = set(S_[S_.strict_clean.astype(str).str.lower() == "true"].patient_id)
    A = P[(P.set == "alptdg_heldout") & P.patient_id.isin(sc) & (P.visit == 1) & P.model.isin(SECTION_C_MODELS)]
    A = A[A.condition.isin(["expert", "auto", "indep"])].pivot_table(index=["patient_id", "model"], columns="condition",
                                                                       values="p").reset_index()
    A["idh"] = A.patient_id.map(y)
    A.to_csv(out / "strict_clean_alptdg_listing.csv", index=False)
    md += [f"Held-out UCSF-ALPTDG strict clean patients ({A.patient_id.nunique()}): per-patient listing only "
           "(strict_clean_alptdg_listing.csv).", ""]
    U = P[(P.set == "ucsd") & P.patient_id.isin(sc)]
    mdc, _ = section_C(U, y, thr, ["auto", "indep"], SECTION_C_MODELS, "UCSD-PTGBM strict clean", min_patients=3)
    return md + mdc


def external_block(P, y, thr, an, prov, out):
    X = P[(P.set == "ucsd") & (P.condition == "expert") & P.patient_id.isin(an)]
    W = X.pivot_table(index="patient_id", columns="model", values="p")
    pid = sorted(W.index)
    yy = np.array([y[p] for p in pid])
    ev = int(yy.sum())
    md = ["## 14. External check: UCSD-PTGBM (first post-treatment scan, expert masks, measured labels only)", "",
          f"Specificity is the inferential quantity; sensitivity and AUROC are descriptive ({ev} events). Multi-task: "
          "not scored on UCSD (supplement item 4).", ""]
    idx = S.boot_idx(yy, B, SEED)
    models = ["armA", RAD, VOL, AGE, "armC", "robust", "imaging_only"]
    rows = [model_row(m, yy, W.loc[pid, m].to_numpy(), classify(W.loc[pid, m].to_numpy(), thr[m]), idx)
            for m in models if m in W]
    md += md_models(rows) + ["", f"Calibration (descriptive; only {ev} events):", "",
                             "| model | calibration intercept | calibration slope | Brier score |", "|---|---|---|---|"]
    cal = []
    for m in models:
        if m not in W:
            continue
        c, T = calibration(yy, W.loc[pid, m].to_numpy())
        T.assign(model=m).to_csv(out / f"calibration_deciles_{m}.csv", index=False)
        md.append(f"| {LABEL[m]} | {f3(c['intercept'])} | {f3(c['slope'])} | {f3(c['brier'])} |")
        cal.append(dict(model=m, **c))
    pd.DataFrame(cal).to_csv(out / "calibration_ucsd.csv", index=False)
    return md + ["", f"Reliability tables by decile: calibration_deciles_<model>.csv. Patients analysed: {len(pid)} "
                     f"({int(yy.sum())} IDH-mutant / {int((yy == 0).sum())} wildtype).", ""]


def e_kc_block(P, y, Lk, R, out):
    import joblib
    md = ["## 15. E and K-c (descriptive; frozen second-stage models, addendum item 2)", ""]
    X = P[(P.set == "alptdg_heldout") & (P.condition == "expert") & (P.visit == 1)]
    W = X.pivot_table(index=["patient_id", "base_scan"], columns="model", values="p").reset_index()
    W = W[W.patient_id.isin(R["pid"])].sort_values("patient_id").reset_index(drop=True)
    st = dict(zip(Lk["strata"].scan_id, Lk["strata"].since_surgery_days))
    ag = dict(zip(Lk["age"].scan_id, Lk["age"].age))
    Z = pd.DataFrame(dict(age=W.base_scan.map(ag).astype(float),
                          tss=W.base_scan.map(st).astype(float).fillna(TSS_CUT),
                          s_imaging_only=W["imaging_only"].astype(float), s_armA=W["armA"].astype(float)))
    yy = np.array([y[p] for p in W.patient_id])
    feats = {"E_model1": ["age", "tss"], "E_model2_primary": ["age", "tss", "s_imaging_only"],
             "E_secondary_armA": ["age", "tss", "s_armA"], "Kc_age": ["age"], "Kc_age_imaging": ["age", "s_imaging_only"]}
    preds = {}
    for k, cols in feats.items():
        m = joblib.load(SECOND / f"{k}.joblib")
        preds[k] = m.predict_proba(Z[cols].to_numpy())[:, 1] if not hasattr(m, "feature_names_in_") else \
            m.predict_proba(Z[cols])[:, 1]
    preds["armA_as_is"] = Z.s_armA.to_numpy()
    md += [f"Patients: {len(yy)} ({int(yy.sum())} IDH-mutant). Time since surgery missing: imputed with the development "
           f"median ({TSS_CUT:.2f} days); missing: {int(W.base_scan.map(st).isna().sum())}.", ""]
    mdk, _ = e_kc(Z, yy, preds, out / "decision_curve_heldout.csv")
    return md + mdk + [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase-a")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rehearsal")
    ap.add_argument("--rerun-after-crash", metavar="SHA256_OF_PHASE_B_STARTED",
                    help="the one documented re-run after a crash (approval line in DECISIONS_LOG.md required)")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
