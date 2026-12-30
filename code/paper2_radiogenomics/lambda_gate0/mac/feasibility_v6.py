"""Part A steps 3c and 4 (Mac): counts and feasibility table on the FINAL split, with the data rules of protocol v6.

  ~/venvs/gate0/bin/python feasibility_v6.py --split <final split folder> --out <new folder>
Reruns the data-verification scripts of 2026-11-27 (~/paper2_datacheck/appendix_b: appendix_b.py, complete_b.py;
counts only, no model) on the final split, then applies protocol v6, Section 4:
  - PID1440 (IDH inferred from the codeletion) is excluded from the external estimates (A10 and the UCSD part
    of A8);
  - the UCSD-PTGBM examination dated on the day of surgery (days from acquisition to surgery = 0): its timing is
    established from the clinical table and the BraTS 2024 expert annotation of that examination (resection-cavity
    label present = acquired after the resection); if it cannot be established the patient is excluded (no other
    examination exists for it);
  - PID1533 stays inferred (1p/19q "relative co-deletion" is not a WHO 2021 codeletion; no original report).
Writes <out>/appendix_b_A1_A10_v6.csv, <out>/patients_appendix_b.csv (per patient of the final split, incl.
encoder eligibility: input of Part B), <out>/data_rules_v6.json and <out>/NOTE_counts_v6.md (differences from the
counts of 2026-11-27)."""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DC = Path.home() / "paper2_datacheck"
APPB = DC / "out/appendixB_2026-11-27"
SCRIPTS = DC / "appendix_b"
GT = Path.home() / "brats_preprocessed/Dataset902_BraTS2024Post/gt_segmentations"
UCSD_XLSX = Path.home() / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"
INFERRED_UCSD = "PID1440"


def day_of_surgery_rule():
    import nibabel as nib
    u = pd.read_excel(UCSD_XLSX, sheet_name="Cinical info").dropna(how="all")
    u.columns = [str(c).strip() for c in u.columns]
    a = "Days from Acquisition to Date of initial surgery, treatment or diagnosis"
    b = "Days from Acquisition to Date of last surgery prior to scan if different"
    z = u[(pd.to_numeric(u[a], errors="coerce") == 0) | (pd.to_numeric(u[b], errors="coerce") == 0)]
    out = []
    for _, rec in z.iterrows():
        bid = rec["BraTS ID"]
        f = GT / f"{bid}.nii.gz"
        labels = {}
        if f.exists():
            arr = np.asarray(nib.load(str(f)).dataobj)
            labels = {int(v): int((arr == v).sum()) for v in np.unique(arr) if v != 0}
        pt = rec.ID.split("_")[0]
        n_exams = int((u.ID.str.split("_").str[0] == pt).sum())
        cavity = labels.get(4, 0)
        decision = ("post-operative examination (same day, after the resection): included" if cavity > 0 else
                    ("timing not established: next confirmed post-treatment examination" if n_exams > 1 else
                     "timing not established and no other examination: patient excluded from the external analysis"))
        out.append(dict(examination=rec.ID, brats_id=bid, days_to_initial_surgery=rec[a], days_to_last_surgery=rec[b],
                        surgery=rec.get("Surgery"), extent=rec.get("Surgery extend"),
                        radiation_days=rec.get("Days from Acquistion to Date of first radiation"),
                        expert_label_voxels=labels, resection_cavity_voxels=cavity, examinations_of_patient=n_exams,
                        evidence="BraTS 2024 expert annotation of this examination contains a resection-cavity label "
                                 f"(label 4, {cavity} voxels)" if cavity else "no resection-cavity label",
                        decision=decision, exclude=cavity == 0 and n_exams == 1, patient=pt))
    return out


def row(code, label, df, definition, note="", pairs=""):
    """= complete_b.py row() (counts, provenance, eligibility per class)"""
    mut, wt = df[df.idh == "mutant"], df[df.idh == "wildtype"]
    r = dict(row=code, label=label, unique_patients=len(df), idh_mutant=len(mut), idh_wildtype=len(wt),
             idh_mut_measured=int((mut.idh_src == "measured").sum()), idh_mut_inferred=int((mut.idh_src == "inferred").sum()),
             idh_wt_measured=int((wt.idh_src == "measured").sum()), idh_wt_inferred=int((wt.idh_src == "inferred").sum()),
             idh_missing=int((~df.idh.isin(["mutant", "wildtype"])).sum()),
             codeleted=int((mut.codel == "codeleted").sum()) if "codel" in mut else 0,
             intact=int((mut.codel == "intact").sum()) if "codel" in mut else 0,
             verified_pre_post_pairs=pairs)
    for k, col in (("segmentation_eligible", "seg_eligible"), ("encoder_eligible_fold0", "encoder_eligible"),
                   ("strict_clean", "strict_clean")):
        e = df[df[col].astype(bool)]
        r[k] = len(e)
        r[k + "_mut"] = int((e.idh == "mutant").sum())
        r[k + "_wt"] = int((e.idh == "wildtype").sum())
    r.update(definition=definition, note=note)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    O = Path(a.out)
    W = O / "frozen/work"
    if O.exists():
        raise SystemExit(f"{O} exists: choose a new folder")
    W.mkdir(parents=True)
    for f in ("manifest.csv", "patients.csv", "splits.json", "patient_links.csv", "suspected_links.csv"):
        shutil.copy(Path(a.split) / f, W / f)
    shutil.copy(APPB / "alptdg_brats_dice.csv", O / "alptdg_brats_dice.csv")
    for s, args in (("appendix_b.py", [str(O), "0.99"]), ("complete_b.py", [str(O)])):
        p = subprocess.run([sys.executable, str(SCRIPTS / s)] + args, capture_output=True, text=True)
        (O / f"{s}.log").write_text(p.stdout + p.stderr)
        if p.returncode:
            raise SystemExit(f"{s} failed: see {O / (s + '.log')}")
    S = pd.read_csv(O / "patients_appendix_b.csv")
    U = pd.read_csv(O / "ucsd_patients_appendix_b.csv")
    rules = dict(day_of_surgery=day_of_surgery_rule())
    excl_ucsd = {INFERRED_UCSD} | {d["patient"] for d in rules["day_of_surgery"] if d["exclude"]}
    rules["ucsd_excluded_from_external_estimates"] = sorted(excl_ucsd)
    rules["ucsd_inferred_idh"] = U[U.idh_src == "inferred"].patient_id.tolist()
    man = pd.read_csv(W / "manifest.csv", dtype={"patient_key": str})
    PID1533 = man[man.patient_key == "PID1533"].patient_id
    rules["PID1533"] = S[S.patient_id.isin(PID1533)][["patient_id", "idh", "idh_src", "codel", "cod_src", "split"]].to_dict("records")
    (O / "data_rules_v6.json").write_text(json.dumps(rules, indent=1, default=str))

    alp_all = S[S.cohorts.str.contains(ALP)]
    alp = alp_all[alp_all.split != "excluded"]
    dev, held = alp[alp.split.str.startswith("fold")], alp[alp.split == "heldout"]
    pdg = S[S.cohorts.str.contains(PDGM) & (S.split != "excluded")]
    paired = S[(S.cohort_group == "both") & (S.split != "excluded")]
    ucsd_all = U[U.idh.isin(["mutant", "wildtype"])]
    ucsd = ucsd_all[~ucsd_all.patient_id.isin(excl_ucsd)]
    long_ = alp[alp.n_alptdg_scans >= 2]
    rq3 = pd.concat([alp[alp.seg_eligible], ucsd[ucsd.seg_eligible]])
    three = lambda d: d[(d.idh == "wildtype") | d.codel.isin(["intact", "codeleted"])]  # noqa: E731
    R = [
        row("ALL", "All ALPTDG (documented IDH)", alp, "UCSF-ALPTDG patients with documented IDH (development + held-out)",
            f"{(alp_all.split == 'excluded').sum()} ALPTDG patients excluded (no documented IDH or genotype conflict)"),
        row("A1", "Development folds (post-treatment, ALPTDG)", dev, "first post-treatment examination",
            "per fold: " + ", ".join(f"{k} {v}" for k, v in dev.split.value_counts().sort_index().items()),
            pairs=int((paired.split.str.startswith("fold")).sum())),
        row("A2", "Held-out (post-treatment, ALPTDG)", held, "first post-treatment examination",
            pairs=int((paired.split == "heldout").sum())),
        row("A3", "3-class (ALPTDG)", three(alp), "IDH-wildtype, or IDH-mutant with 1p/19q known",
            f"development {len(three(dev))} / held-out {len(three(held))}"),
        row("A4", "PDGM binary IDH (pre-operative)", pdg, "UCSF-PDGM patients with documented IDH",
            f"development {pdg.split.str.startswith('fold').sum()} / held-out {(pdg.split == 'heldout').sum()}"),
        row("A5", "PDGM 1p/19q (exploratory)", pdg[(pdg.idh == "mutant") & pdg.codel.isin(["intact", "codeleted"])],
            "IDH-mutant PDGM patients with 1p/19q known", "PID1533 counted as inferred intact"),
        row("A6", "Verified pre/post pairs", paired, "PDGM and ALPTDG linked by the providers' mapping sheet",
            f"held-out {(paired.split == 'heldout').sum()} (never used before stage 6)", pairs=len(paired)),
        row("A7", "Longitudinal (ALPTDG, both examinations)", long_, ">= 2 post-treatment examinations"),
        row("A8", "RQ3 combined effect", rq3, ">= 1 segmentation-eligible fold model: ALPTDG + UCSD-PTGBM",
            f"ALPTDG {int(alp.seg_eligible.sum())} + UCSD {int(ucsd.seg_eligible.sum())} (UCSD excluded: "
            f"{', '.join(sorted(excl_ucsd))})"),
        dict(row="A9", label="RQ3 single errors", unique_patients="after masks", definition="needs the nnU-Net masks"),
        row("A10_available", "UCSD-PTGBM available cohort (documented IDH)", ucsd_all,
            "UCSD-PTGBM patients with documented IDH, before the protocol v6 exclusions",
            f"{len(U)} patients in the table; {int(U.idh.isna().sum())} without documented IDH; 1 genotype conflict "
            "(PID1460)"),
        row("A10", "UCSD-PTGBM final analysis population (binary IDH only)", ucsd,
            "first post-treatment examination; measured IDH only; after the protocol v6 exclusions",
            f"{len(U)} in the table; {int(U.idh.isna().sum())} without documented IDH; 1 genotype conflict "
            f"(PID1460); excluded from the external estimates: {', '.join(sorted(excl_ucsd))}"),
    ]
    T = pd.DataFrame(R)
    num = [c for c in T.columns if c not in ("row", "label", "unique_patients", "verified_pre_post_pairs",
                                             "definition", "note")]
    T[num] = T[num].astype("Int64")
    T.to_csv(O / "appendix_b_A1_A10_v6.csv", index=False)
    old = pd.read_csv(APPB / "appendix_b_A1_A10_complete.csv")
    cmp = []
    for r in T.itertuples():
        o = old[old.row == r.row]
        if len(o) and r.row != "A9":
            o = o.iloc[0]
            for k in ("unique_patients", "segmentation_eligible", "encoder_eligible_fold0", "strict_clean"):
                if k in o and str(o[k]) != str(getattr(r, k)):
                    cmp.append(dict(row=r.row, quantity=k, before_2026_11_27=o[k], final=getattr(r, k)))
    C = pd.DataFrame(cmp)
    sha = __import__("hashlib").sha256((W / "splits.json").read_bytes()).hexdigest()
    lines = ["# Feasibility counts on the final split (protocol v6)", "", f"final split SHA-256: {sha}", "",
             "## Data rules (protocol v6, Section 4)", ""]
    for d in rules["day_of_surgery"]:
        lines.append(f"- Examination dated on the day of surgery: {d['examination']} ({d['brats_id']}; surgery "
                     f"{d['surgery']}, {d['extent']}; {d['examinations_of_patient']} examination(s)). Evidence: "
                     f"{d['evidence']}. Decision: **{d['decision']}**.")
    lines += [f"- Excluded from the external estimates (A8 UCSD part, A10): {', '.join(sorted(excl_ucsd))} (inferred IDH: "
              f"{rules['ucsd_inferred_idh']}).",
              f"- PID1533: {rules['PID1533']} (kept inferred: no original molecular report).", "",
              "## Rows", "", "```", T.drop(columns=["definition"]).to_string(index=False), "```", "",
              "## Changes from the counts of 2026-11-27", "",
              C.to_string(index=False) if len(C) else "none"]
    (O / "NOTE_counts_v6.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
