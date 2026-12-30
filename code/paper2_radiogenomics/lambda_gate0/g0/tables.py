"""Step 5.2-5.4: feature, clinical and label tables (parquet), joined with the CURRENT split (after the duplicate check).

  python -m g0.tables
outputs/tables/
  scans.parquet                   every scan: scan_id, patient_id, cohort, timepoint, split, first_exam flag
  pyradiomics_dev.parquet         development-fold patients only (Gate 0 reads only *_dev files)
  volumetric_dev.parquet
  pyradiomics_other.parquet       patients without documented IDH (not used by Gate 0)
  LOCKED_heldout_pyradiomics.parquet, LOCKED_heldout_volumetric.parquet   held-out scans, never read before stage 6
  age_dev.parquet                 age at the examination (development patients): the only clinical model input
  strata_dev.parquet              time since surgery, radiotherapy, chemotherapy, treatment at the scan (development):
                                  STRATIFICATION ONLY, never a model input (clinical.FORBIDDEN_INPUTS)
  LOCKED_heldout_age.parquet, LOCKED_heldout_strata.parquet   held-out patients (never read before stage 6)
  labels_dev.parquet              development patients: binary IDH + provenance (measured / inferred), 1p/19q
Every feature table has patient_id, scan_id, timepoint, cohort, pyradiomics_version, config_hash. First exam: ALPTDG =
the earliest post-treatment scan (time since surgery, then time point); PDGM = the pre-operative scan of the smallest
PDGM identifier of the patient."""
import json

import numpy as np
import pandas as pd

from .common import ALP, PDGM, cfg_hash, md_table, out, split_dir, write_md
from radiogenomics.clinical import FORBIDDEN_INPUTS, scan_clinical
from radiogenomics.labels import parse_codel, parse_idh, parse_who2021


def sources(dx, idh_f, cod_f):
    """label provenance, as in the data verification (appendix_b.py)"""
    d_idh, d_cod = parse_who2021(dx)
    i, c = parse_idh(idh_f), parse_codel(cod_f)
    idh = d_idh or i
    idh_src = "measured" if idh else None
    cod = d_cod or c
    if idh is None and cod == "codeleted":
        idh, idh_src = "mutant", "inferred"
    cod_src = None
    if cod is not None:
        cod_src = "measured" if (c is not None or (d_cod == "codeleted" and "codel" in str(dx).lower())) else "inferred"
    return idh_src, cod_src


def parts(tag):
    rows = {}
    for p in sorted(out(f"features/parts/{tag}").glob("*.json")):
        d = json.loads(p.read_text())
        rows[d["scan_id"]] = d
    return rows


def main():
    import radiomics
    sd = split_dir()
    man = pd.read_csv(sd / "manifest.csv", dtype={"patient_key": str})
    pat = pd.read_csv(sd / "patients.csv")
    split = dict(zip(pat.patient_id, pat.split))
    man["split"] = man.patient_id.map(split).fillna("excluded")
    clin = scan_clinical(man).merge(man[["scan_id", "patient_id", "patient_key", "split"]], on="scan_id")
    clin["tp"] = pd.to_numeric(clin.timepoint, errors="coerce").fillna(1)
    a = clin[clin.cohort == ALP].sort_values(["patient_id", "since_surgery_days", "tp", "scan_id"])
    p = clin[clin.cohort == PDGM].sort_values(["patient_id", "patient_key"])
    first = set(a.groupby("patient_id").head(1).scan_id) | set(p.groupby("patient_id").head(1).scan_id)
    scans = man[["scan_id", "patient_id", "patient_key", "cohort", "timepoint", "split"]].copy()
    scans["first_exam"] = scans.scan_id.isin(first)
    T = out("tables", dir=True)
    scans.to_parquet(T / "scans.parquet", index=False)

    meta = dict(pyradiomics_version=radiomics.__version__, config_hash=cfg_hash("radiomics_gate0.yaml"))
    P = {**parts("ALPTDG"), **parts("PDGM")}
    for kind in ("pyradiomics", "volumetric"):
        rows = [dict(scan_id=s, **d[kind]) for s, d in P.items()]
        F = pd.DataFrame(rows)
        F = scans[["patient_id", "scan_id", "timepoint", "cohort", "split", "first_exam"]].merge(F, on="scan_id", how="inner")
        for k, v in meta.items():
            F[k] = v
        F[F.split.str.startswith("fold")].to_parquet(T / f"{kind}_dev.parquet", index=False)
        F[F.split == "excluded"].to_parquet(T / f"{kind}_other.parquet", index=False)
        F[F.split == "heldout"].to_parquet(T / f"LOCKED_heldout_{kind}.parquet", index=False)
    age = clin[["scan_id", "patient_id", "cohort", "timepoint", "split", "age"]].assign(**meta)
    st = clin[["scan_id", "patient_id", "cohort", "timepoint", "split", "since_surgery_days", "rt_before",
               "chemo_before", "on_treatment"]]
    for name, df in (("age", age), ("strata", st)):
        df[df.split.str.startswith("fold")].to_parquet(T / f"{name}_dev.parquet", index=False)
        df[df.split == "heldout"].to_parquet(T / f"LOCKED_heldout_{name}.parquet", index=False)
    assert not (set(st.columns[5:]) - FORBIDDEN_INPUTS), "strata columns must be listed as forbidden inputs"

    src = man.apply(lambda r: sources(r.diagnosis, r.idh_raw, r.codel_raw), axis=1, result_type="expand")
    man[["idh_src", "cod_src"]] = src
    prov = man.groupby("patient_id").agg(
        idh_provenance=("idh_src", lambda s: "measured" if (s == "measured").any() else ("inferred" if (s == "inferred").any() else "missing")),
        codel_provenance=("cod_src", lambda s: "measured" if (s == "measured").any() else ("inferred" if (s == "inferred").any() else "missing")))
    lab = pat[pat.split.str.startswith("fold")][["patient_id", "cohorts", "cohort_group", "split", "subtype", "idh", "codel"]]
    lab = lab.merge(prov, left_on="patient_id", right_index=True, how="left")
    lab["idh_binary"] = np.where(lab.idh == "mutant", 1, np.where(lab.idh == "wildtype", 0, -1))
    lab.to_parquet(T / "labels_dev.parquet", index=False)

    n = lambda f: len(pd.read_parquet(T / f))  # noqa: E731
    summ = pd.DataFrame([dict(table=f, rows=n(f)) for f in sorted(x.name for x in T.glob("*.parquet"))])
    write_md(out("reports/05_tables.md"), [
        "# 5. Tables", "", f"split: {sd}", f"PyRadiomics {meta['pyradiomics_version']}, configuration hash "
        f"{meta['config_hash']}", f"scans with features: {len(P)} of {len(man)}", ""] + md_table(summ) + [
        "", f"PyRadiomics columns: {sum(1 for c in pd.read_parquet(T / 'pyradiomics_dev.parquet').columns if '__' in c)}",
        f"volumetric columns: {pd.read_parquet(T / 'volumetric_dev.parquet').shape[1] - 8}",
        "labels_dev.parquet holds the true labels: Gate 0 only permutes them (shuffled test) until the approval."])


if __name__ == "__main__":
    main()
