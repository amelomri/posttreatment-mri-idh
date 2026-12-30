"""Mac: builds inputs_final/ (label-free) for Phase A. Reads ID, path, eligibility and age columns only (usecols);
never an IDH, 1p/19q or other molecular or outcome column. LOCKED_heldout_age.parquet: schema checked first
(check_age_schema.py), then columns scan_id + age only. UCSD ages: UCSD_age_only.csv (extract_ucsd_age.py).
  ~/venvs/gate0/bin/python -I prepare_final_bundle.py [--ucsd-paths <csv>] [--out ~/paper2_final_bundle/inputs]

Writes: final_scans.csv, ages_final.csv, a0_scans.csv, a0_reference.csv, a0_radiomics_ref.csv, a0_radiomics_row.json,
models_final.json, nnunet_sha256.json, frozen_hashes.json, id_tokens.json, fs_allowed.json, splits_v2.json,
gate12.yaml, pyradiomics_params.yaml, gate0_versions.json, SHA256SUMS_inputs; prints a summary (counts only).
--ucsd-paths: after L1, a CSV scan_id,t1n,t1c,t2w,t2f,expert_mask,label_map (paths relative to the UCSD data root);
without it the UCSD paths stay EMPTY (placeholders) and Phase A refuses to run on them."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

H = Path.home()
PRJ = H / "paper2_radiogenomics"
sys.path.insert(0, str(PRJ / "lambda_amend"))
from g12.inputs import mask_source  # noqa: E402  (frozen rule: first clean fold; M1 if no fold saw the patient)

G0 = H / "paper2_gate0_lambda/gate0v6_20261129_1213"
SPLIT = G0 / "outputs/split/v2"
TABLES = G0 / "outputs/tables"
APPB = H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213"
AMB = H / "paper2_amend_bundle/inputs"
PASSC = H / "paper2_amend_results/amend_20261204_1440/run"
G12H = H / "paper2_gate12_results/helpers/runs"
UCSD_AGE = H / "paper2_final_bundle/ages/UCSD_age_only.csv"
UCSD_AGE_SHA = "92c2b9df076b302137a9dee74c180f12e54f2a6c20c982f0a542708597dc5403"
UCSD_XLSX = PRJ / "data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
UCSD_XLSX_SHA = "bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d"
SPLIT_SHA = "70c678c8f6bb76e28b4a56c24fe2805b81dec40f8f4740b1e375d12106583fd2"
INDEP_SHA = "4d377e696cc37838de85c1b33eb43adf73f8b69e42a39de9a3aac615683f3ef9"
AMEND_LOCK_SHA = "507f14b80bde9dae498fde6262daa290d9933d2545ecbac60aacc08d99cf5cba"
AMEND_CODE = "085f284564f1cce6bd15612c85d42e488bd6d1cf3d53d8c1d398d07c14ae8488"
PATHS = ["scan_id", "cohort", "patient_key", "timepoint", "t1n", "t1c", "t2w", "t2f", "expert_mask", "label_map",
         "patient_id"]
COLUMNS = ["scan_id", "patient_id", "cohort", "set", "visit", "root", "t1n", "t1c", "t2w", "t2f", "expert_mask",
           "label_map", "eligible_source", "strict_clean"]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def src(fs):
    s = mask_source(fs)
    return s or ""


def build_scans(ucsd_paths):
    if sha(SPLIT / "splits.json") != SPLIT_SHA:
        sys.exit("splits.json differs from the frozen split v2")
    sp = json.loads((SPLIT / "splits.json").read_text())
    held = set(sp["heldout"])
    S = pd.read_parquet(TABLES / "scans.parquet", columns=["scan_id", "patient_id", "patient_key", "cohort",
                                                             "timepoint", "split", "first_exam"])
    M = pd.read_csv(SPLIT / "manifest.csv", usecols=PATHS, dtype={"patient_key": str}).set_index("scan_id")
    A = pd.read_csv(APPB / "patients_appendix_b.csv", usecols=["patient_id", "folds_seen", "seg_eligible",
                                                               "strict_clean"]).set_index("patient_id")
    # ---- UCSF-ALPTDG held-out: visit 1 = Gate 0 first examination, visit 2 = the other examination of that key
    H1 = S[(S.cohort == "UCSF-ALPTDG") & (S.split == "heldout")]
    rows = []
    for pid, g in H1.groupby("patient_id"):
        f = g[g.first_exam.astype(bool)]
        if len(f) != 1:
            sys.exit(f"{pid}: {len(f)} first examinations")
        f = f.iloc[0]
        o = g[(g.patient_key == f.patient_key) & (g.scan_id != f.scan_id)]
        if len(o) > 1:
            sys.exit(f"{pid}: more than 2 examinations of key {f.patient_key}")
        for v, sid in [(1, f.scan_id)] + [(2, x) for x in o.scan_id]:
            m = M.loc[sid]
            el = bool(A.loc[pid, "seg_eligible"])
            rows.append(dict(scan_id=sid, patient_id=pid, cohort="UCSF-ALPTDG", set="alptdg_heldout", visit=v,
                             root="gate0", t1n=m.t1n, t1c=m.t1c, t2w=m.t2w, t2f=m.t2f, expert_mask=m.expert_mask,
                             label_map=m.label_map, eligible_source=src(A.loc[pid, "folds_seen"]) if el else "",
                             strict_clean=bool(A.loc[pid, "strict_clean"])))
    n_other = len(H1) - len(rows)
    # ---- the 12 verified held-out pre/post pairs: the PDGM pre-operative examination (expert mask only)
    L = pd.read_csv(SPLIT / "patient_links.csv", dtype=str)
    hp = S[(S.cohort == "UCSF-PDGM") & (S.split == "heldout")]
    ha = H1.assign(patient_key=H1.patient_key.astype(str))
    pairs = []
    for r in L.itertuples():
        a = ha[ha.patient_key == r.alptdg_key]
        p = hp[hp.patient_key == r.pdgm_key]
        if len(a) and len(p):
            if a.patient_id.iloc[0] != p.patient_id.iloc[0]:
                sys.exit(f"link {r.pdgm_key}/{r.alptdg_key}: different patient ids")
            pf = p[p.first_exam.astype(bool)] if p.first_exam.astype(bool).any() else p.iloc[:1]
            pairs.append(pf.iloc[0])
    P = pd.DataFrame(pairs).drop_duplicates("scan_id")
    if len(P) != 12 or P.patient_id.nunique() != 12:
        sys.exit(f"{len(P)} held-out pair examinations ({P.patient_id.nunique()} patients), expected 12")
    for r in P.itertuples():
        m = M.loc[r.scan_id]
        rows.append(dict(scan_id=r.scan_id, patient_id=r.patient_id, cohort="UCSF-PDGM", set="pdgm_pair", visit=0,
                         root="gate0", t1n=m.t1n, t1c=m.t1c, t2w=m.t2w, t2f=m.t2f, expert_mask=m.expert_mask,
                         label_map=m.label_map, eligible_source="", strict_clean=False))
    # ---- UCSD-PTGBM: first scan of every patient of the table (178); paths from L1 (placeholders until then)
    U = pd.read_csv(APPB / "ucsd_patients_appendix_b.csv", usecols=["patient_id", "first_scan", "folds_seen",
                                                                    "seg_eligible", "strict_clean"])
    up = pd.read_csv(ucsd_paths, dtype=str).set_index("scan_id") if ucsd_paths else None
    for r in U.itertuples():
        x = up.loc[r.first_scan] if up is not None and r.first_scan in up.index else None
        rows.append(dict(scan_id=r.first_scan, patient_id=r.patient_id, cohort="UCSD-PTGBM", set="ucsd", visit=1,
                         root="ucsd", **{k: (x[k] if x is not None else "") for k in
                                         ("t1n", "t1c", "t2w", "t2f", "expert_mask", "label_map")},
                         eligible_source=src(r.folds_seen) if bool(r.seg_eligible) else "",
                         strict_clean=bool(r.strict_clean)))
    F = pd.DataFrame(rows, columns=COLUMNS)
    if F.scan_id.duplicated().any():
        sys.exit("duplicated scan ids")
    return F, held, sp, n_other


def build_ages(F):
    names = pq.read_schema(TABLES / "LOCKED_heldout_age.parquet").names
    allowed = {"scan_id", "patient_id", "cohort", "timepoint", "split", "age", "pyradiomics_version", "config_hash"}
    if set(names) - allowed:
        sys.exit(f"LOCKED_heldout_age.parquet has columns outside the label-free set: {set(names) - allowed}")
    A = pd.read_parquet(TABLES / "LOCKED_heldout_age.parquet", columns=["scan_id", "age"])
    if sha(UCSD_AGE) != UCSD_AGE_SHA:
        sys.exit("UCSD_age_only.csv differs from its recorded SHA-256")
    U = pd.read_csv(UCSD_AGE).rename(columns={"ID": "scan_id"})
    ages = pd.concat([A[A.scan_id.isin(F.scan_id)], U[U.scan_id.isin(F.scan_id)]], ignore_index=True)
    return ages[["scan_id", "age"]].sort_values("scan_id").reset_index(drop=True)


def build_a0():
    D = pd.read_csv(AMB / "dev_scans.csv")
    ag = pd.read_csv(AMB / "ages_dev.csv")
    E = pd.read_csv(AMB / "eligibility_dev.csv")
    E = E[E.seg_eligible.astype(str).str.lower().isin(["true", "1"])]
    C = pd.read_csv(PASSC / "jobs/post__detinf/detinf_predictions.csv")
    corr = C[C.condition.str.startswith(("restoreET", "relabelET"))].patient_id.unique()
    chosen = []
    for k in (0, 2, 4):
        cand = sorted(set(E.patient_id) & set(D[D.fold == k].patient_id) & set(corr))
        chosen.append(cand[0])
    A = D[D.patient_id.isin(chosen) & D.visit.isin([1, 2])].merge(ag, on="scan_id", how="left")
    A["eligible_source"] = A.patient_id.map(dict(zip(E.patient_id, E.folds_seen.map(src))))
    A["set"] = "a0_dev"
    ref = C[C.patient_id.isin(chosen)][["scan_id", "base_scan", "condition", "patient_id", "visit", "fold", "variant",
                                        "seed", "p_mut", "p0", "p1", "p2"]]
    return A, ref, chosen


def build_a0_radiomics(A):
    sid = A[A.visit == 1].scan_id.iloc[0]
    R = pd.read_parquet(TABLES / "pyradiomics_dev.parquet")
    R = R[R.scan_id == sid]
    cols = ["scan_id"] + [c for c in R.columns if "__" in c]
    man = pd.read_csv(SPLIT / "manifest.csv", usecols=["scan_id", "cohort", "t1n", "t1c", "t2w", "t2f", "expert_mask",
                                                        "brain_mask", "label_map"]).set_index("scan_id")
    row = man.loc[sid].to_dict() | {"scan_id": sid}
    row = {k: (None if isinstance(v, float) else v) for k, v in row.items()}
    return R[cols], row


def build_models():
    M = json.loads((PASSC / "models.json").read_text())
    Hs = json.loads((PASSC / "models_sha256.json").read_text())
    out = {}
    for v, d in M.items():
        out[v] = {k: dict(path=p.replace("/home/ubuntu/", ""), sha256=Hs[v][k]) for k, p in d.items()}
    out["multitask"] = {}
    for w in (1, 2, 3):
        for line in (G12H / f"gate12_20261130_1451_w{w}/SHA256SUMS").read_text().splitlines():
            m = re.match(r"([0-9a-f]{64})\s+jobs/train__multitask__true__f(\d)_s(\d)/best\.pt$", line)
            if m:
                key = f"f{m.group(2)}_s{m.group(3)}"
                if key in out["multitask"]:
                    sys.exit(f"multi-task {key} finished twice")
                out["multitask"][key] = dict(path=f"amel-filesystem/paper2/gate12w/runs/gate12_20261130_1451_w{w}/"
                                                  f"jobs/train__multitask__true__{key}", sha256=m.group(1))
    if {v: len(d) for v, d in out.items()} != {v: 15 for v in out} or len(out) != 5:
        sys.exit(f"models: {({v: len(d) for v, d in out.items()})}")
    return out


def ucsd_brats_ids():
    """the two ID columns of the frozen UCSD table (A "ID", B "BraTS ID"; check_ids_L1.py rule): tokens only"""
    from openpyxl import load_workbook
    if sha(UCSD_XLSX) != UCSD_XLSX_SHA:
        sys.exit("frozen UCSD table differs")
    wb = load_workbook(UCSD_XLSX, read_only=True, data_only=True)
    rows = wb["Cinical info"].iter_rows(min_col=1, max_col=2, values_only=True)
    head = next(rows)
    if tuple(str(h).strip() for h in head) != ("ID", "BraTS ID"):
        sys.exit(f"columns A-B are {head}")
    b = sorted({str(y).strip() for x, y in rows if y})
    wb.close()
    return b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ucsd-paths")
    ap.add_argument("--out", default=str(H / "paper2_final_bundle/inputs"))
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists():
        for f in out.iterdir():
            f.chmod(0o644)
        shutil.rmtree(out)
    out.mkdir(parents=True)
    F, held, sp, n_other = build_scans(a.ucsd_paths)
    ages = build_ages(F)
    A, ref, chosen = build_a0()
    R, row = build_a0_radiomics(A)
    models = build_models()
    F.to_csv(out / "final_scans.csv", index=False)
    ages.to_csv(out / "ages_final.csv", index=False)
    A[["scan_id", "patient_id", "fold", "visit", "t1n", "t1c", "t2w", "t2f", "expert_mask", "label_map", "age",
       "eligible_source", "set"]].to_csv(out / "a0_scans.csv", index=False)
    ref.to_csv(out / "a0_reference.csv", index=False)
    R.to_csv(out / "a0_radiomics_ref.csv", index=False)
    (out / "a0_radiomics_row.json").write_text(json.dumps(row, indent=1))
    (out / "models_final.json").write_text(json.dumps(models, indent=1))
    nn = {}
    for line in (AMB / "nnunet_sha256.txt").read_text().splitlines():
        h, f = line.split()
        nn[f.split("/")[0]] = h
    nn["independent"] = INDEP_SHA
    (out / "nnunet_sha256.json").write_text(json.dumps(nn, indent=1))
    (out / "frozen_hashes.json").write_text(json.dumps(dict(amend_lock_json=AMEND_LOCK_SHA, amend_code=AMEND_CODE,
                                                            split=SPLIT_SHA), indent=1))
    # identifiers of the held-out and external examinations / patients (filesystem check of A0)
    alp = F[F.set == "alptdg_heldout"]
    keys = sorted({s.split("__")[1].split("_")[0] for s in alp.scan_id})
    exact = sorted({f"ALPTDG__{k}" for k in keys} | {f"ALPTDG/{k}/" for k in keys} | {f"{k}_time" for k in keys}
                   | {"UCSD-PTGBM-"} | set(ucsd_brats_ids()))
    S = pd.read_parquet(TABLES / "scans.parquet", columns=["patient_key", "cohort", "split"])
    pdgm = sorted(S[(S.cohort == "UCSF-PDGM") & (S.split == "heldout")].patient_key.astype(str))
    word = sorted(set(sp["heldout"]) | set(pdgm))
    (out / "id_tokens.json").write_text(json.dumps(dict(exact=exact, word=word), indent=1))
    allowed = json.loads((H / "paper2_final_prelaunch/fs_allowed.json").read_text()) \
        if (H / "paper2_final_prelaunch/fs_allowed.json").exists() else dict(sha256=[], files={})
    (out / "fs_allowed.json").write_text(json.dumps(allowed, indent=1))
    shutil.copy(SPLIT / "splits.json", out / "splits_v2.json")
    shutil.copy(PRJ / "lambda_gate12/configs/gate12.yaml", out / "gate12.yaml")
    shutil.copy(H / "paper2_stage6_results/FINAL/pyradiomics_params.yaml", out / "pyradiomics_params.yaml")
    (out / "gate0_versions.json").write_text(json.dumps(dict(numpy="1.26.4", scipy="1.13.1", SimpleITK="2.4.1",
                                                             nibabel="5.3.2", pyradiomics="3.1.0a2.post8+g6a761c4"),
                                                        indent=1))
    sums = "".join(f"{sha(f)}  {f.name}\n" for f in sorted(out.iterdir()) if f.name != "SHA256SUMS_inputs")
    (out / "SHA256SUMS_inputs").write_text(sums)
    for f in out.iterdir():
        f.chmod(0o444)
    # summary: counts only
    print(f"inputs_final written to {out}")
    print(f"  examinations: {F.groupby('set').size().to_dict()}; ALPTDG held-out patients "
          f"{alp.patient_id.nunique()} (visit 1 {int((alp.visit == 1).sum())}, visit 2 {int((alp.visit == 2).sum())}; "
          f"{n_other} other-identifier examinations without a visit, not used)")
    print(f"  eligible-fold source: {F[F.eligible_source != ''].groupby(['set', 'eligible_source']).size().to_dict()}")
    print(f"  eligible patients: ALPTDG {alp[alp.eligible_source != ''].patient_id.nunique()}, UCSD "
          f"{F[(F.set == 'ucsd') & (F.eligible_source != '')].patient_id.nunique()}; strict clean: "
          f"{F[F.strict_clean.astype(bool)].groupby('set').patient_id.nunique().to_dict()}")
    print(f"  ages: {len(ages)} of {len(F)} examinations; UCSD paths filled: "
          f"{int((F[F.set == 'ucsd'].t1n != '').sum())} of {int((F.set == 'ucsd').sum())}")
    print(f"  A0 patients {chosen}: {len(A)} examinations, {len(ref)} reference predictions; radiomics reference "
          f"{row['scan_id']} ({R.shape[1] - 1} features)")
    print(f"  models: { {v: len(d) for v, d in models.items()} }; nnU-Net {len(nn)}; id tokens {len(exact)} + "
          f"{len(word)}; allowed SHA-256 {len(allowed['sha256'])}")
    print(f"  SHA256SUMS_inputs {sha(out / 'SHA256SUMS_inputs')}")


if __name__ == "__main__":
    main()
