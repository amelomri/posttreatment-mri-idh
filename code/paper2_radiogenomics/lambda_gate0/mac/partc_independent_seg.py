"""PART C.1 (counts only, no training): BraTS 2024 GLI post-treatment training data that would remain for an
independent segmentation model after removing every examination of every UCSF-ALPTDG and UCSD-PTGBM patient,
including linked identifiers.

  ~/venvs/gate0/bin/python partc_independent_seg.py [--out DIR]
Sources: BraTS-PTG supplementary metadata (site, site subject ID, train / additional / validation per BraTS case),
the 1350 training labels (gt_segmentations), the ALPTDG-BraTS Dice matching (2026-11-27), the UCSD-PTGBM clinical
table (official BraTS IDs), the ALPTDG-PDGM mapping and the frozen split (linked identifiers).
Removal unit = the person: a BraTS patient (BraTS-GLI-NNNNN, all its time points) is removed if any of its cases is
(a) matched to an ALPTDG examination (Dice >= 0.99), (b) listed for a UCSD-PTGBM patient, (c) a UCSF case whose site
subject ID names an ALPTDG patient, (d) a UCSD case whose site subject ID names a UCSD-PTGBM patient; and every BraTS
patient connected to a removed one through a shared site patient is removed too (connected components).
Completeness checks: no remaining case from UCSF or UCSD, none matched to ALPTDG, none named in the UCSD table, none
whose site subject ID names an ALPTDG or UCSD-PTGBM patient."""
import argparse
import json
from pathlib import Path

import pandas as pd

H = Path.home()
META = H / "Documents/BraTS-PTG supplementary demographic information and metadata.xlsx"
GT = H / "brats_preprocessed/Dataset902_BraTS2024Post/gt_segmentations"
SPLITS = H / "paper2_radiogenomics/models/nnunet_v1/splits_final.json"
APPB = H / "paper2_datacheck/out/appendixB_2026-11-27"
UCSD_XLSX = H / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
bp = lambda c: c.rsplit("-", 1)[0]  # noqa: E731


class UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(H / "paper2_datacheck/out/partC_counts"))
    O = Path(ap.parse_args().out)
    O.mkdir(parents=True, exist_ok=True)
    m = pd.read_excel(META)
    m.columns = [c.strip() for c in m.columns]
    m["set"] = m["Train/Test/Validation"].str.strip()
    m["case"] = m["BraTS Subject ID"].str.strip()
    m["brats_patient"] = m.case.map(bp)
    m["ssid"] = m["Site Subject ID"].astype(str).str.strip()
    gt = sorted(f.name[:-7] for f in GT.glob("BraTS-GLI-*.nii.gz"))
    checks = {"metadata 'Train' cases = the 1350 training labels": set(m[m.set == "Train"].case) == set(gt)}
    # identifiers of our cohorts
    D = pd.read_csv(APPB / "alptdg_brats_dice.csv", dtype={"patient": str})
    alp_cases = set(D[D.best_dice_wt >= 0.99].best)
    alp_patients = set(D.patient.astype(str))
    u = pd.read_excel(UCSD_XLSX, sheet_name="Cinical info").dropna(how="all")
    u.columns = [str(c).strip() for c in u.columns]
    ucsd_cases = set(u["BraTS ID"].dropna().astype(str).str.strip())
    ucsd_patients = set(u.ID.str.split("_").str[0])
    # site patient of each case: UCSF 'EXAM0001' -> ALPTDG PID0223 (time point digit); UCSD 'PID1320_02' -> patient
    def site_patient(r):
        if r.Site == "UCSF" and r.ssid not in ("nan", ""):
            return "UCSF:" + r.ssid[:-1]
        if r.Site == "UCSD" and r.ssid not in ("nan", ""):
            return "UCSD:" + r.ssid.split("_")[0]
        return None
    m["site_patient"] = m.apply(site_patient, axis=1)
    reason = {}
    for r in m.itertuples():
        why = []
        if r.case in alp_cases:
            why.append("Dice-matched to an ALPTDG examination")
        if r.case in ucsd_cases:
            why.append("listed in the UCSD-PTGBM table")
        if r.site_patient and r.site_patient.startswith("UCSF:") and r.site_patient[5:] in alp_patients:
            why.append("UCSF site ID of an ALPTDG patient")
        if r.site_patient and r.site_patient.startswith("UCSD:") and r.site_patient[5:] in ucsd_patients:
            why.append("UCSD site ID of a UCSD-PTGBM patient")
        reason[r.case] = why
    # persons: BraTS patients connected through a shared site patient
    uf = UF()
    for r in m.itertuples():
        uf.find("B:" + r.brats_patient)
        if r.site_patient:
            uf.union("B:" + r.brats_patient, "S:" + r.site_patient)
    m["person"] = ["B:" + b for b in m.brats_patient]
    m["person"] = m.person.map(uf.find)
    flagged = set(m[m.case.map(lambda c: bool(reason[c]))].person)
    m["removed"] = m.person.isin(flagged)
    m["removal_reason"] = m.case.map(lambda c: "; ".join(reason[c]))
    m.loc[m.removed & (m.removal_reason == ""), "removal_reason"] = "same person as a removed case (other time point)"
    m.to_csv(O / "brats2024_cases_removal.csv", index=False,
             columns=["case", "brats_patient", "Site", "set", "site_patient", "removed", "removal_reason"])
    keep = m[~m.removed]
    # completeness
    checks["no remaining case Dice-matched to ALPTDG"] = not (set(keep.case) & alp_cases)
    checks["no remaining case listed in the UCSD-PTGBM table"] = not (set(keep.case) & ucsd_cases)
    checks["no remaining case with a site ID of an ALPTDG or UCSD-PTGBM patient"] = not keep.case.map(lambda c: bool(reason[c])).any()
    unk = keep[keep.Site.isin(["UCSF", "UCSD"])]
    checks["no remaining UCSF case"] = not (keep.Site == "UCSF").any()
    checks["no remaining BraTS patient shares a person with a removed case"] = not (set(keep.person) & flagged)
    checks["all 596 ALPTDG examinations matched to a removed case"] = len(alp_cases) == 596 and alp_cases <= set(m[m.removed].case)
    miss = ucsd_cases - set(m.case)
    checks[f"UCSD-PTGBM BraTS IDs absent from the metadata ({len(miss)}) are not training cases either"] = not (miss & set(gt))
    # conservative version: the whole UCSF and UCSD sites removed (identity of UCSD cases without site ID unknown)
    m["removed_conservative"] = m.removed | m.Site.isin(["UCSF", "UCSD"])
    keepc = m[~m.removed_conservative]
    sp = json.loads(SPLITS.read_text())
    pool = set().union(*[set(s["train"]) | set(s["val"]) for s in sp])

    def summary(df, label):
        return dict(set=label, examinations=len(df), patients=df.brats_patient.nunique(), centres=df.Site.nunique(),
                    per_centre="; ".join(f"{s} {g.brats_patient.nunique()} patients / {len(g)} examinations"
                                         for s, g in df.groupby("Site")))
    rows = []
    for st in ("Train", "Train-additional", "Validation"):
        rows.append(summary(m[m.set == st], f"{st}: all"))
        rows.append(summary(m[(m.set == st) & m.removed], f"{st}: removed (ALPTDG / UCSD-PTGBM persons)"))
        rows.append(summary(keep[keep.set == st], f"{st}: REMAINING"))
    rows.append(summary(keep[keep.set.isin(["Train", "Train-additional"])], "Train + Train-additional: REMAINING"))
    rows.append(summary(keep[keep.case.isin(pool)], "remaining within our 1080-case nnU-Net CV pool"))
    for st in ("Train", "Train-additional", "Validation"):
        rows.append(summary(keepc[keepc.set == st], f"{st}: REMAINING, conservative (whole UCSF and UCSD sites removed)"))
    rows.append(summary(keepc[keepc.set.isin(["Train", "Train-additional"])],
                        "Train + Train-additional: REMAINING, conservative"))
    S = pd.DataFrame(rows)
    S.to_csv(O / "partC1_independent_segmentation_counts.csv", index=False)
    ok = all(checks.values())
    m.to_csv(O / "brats2024_cases_removal.csv", index=False, columns=["case", "brats_patient", "Site", "set",
             "site_patient", "removed", "removed_conservative", "removal_reason"])
    lines = ["# Part C.1: BraTS 2024 training data for an independent segmentation model (counts only)", "",
             "Removed: every examination of every person with a UCSF-ALPTDG or UCSD-PTGBM examination in BraTS 2024 "
             "(Dice matching of all 596 ALPTDG examinations; official BraTS IDs of the UCSD-PTGBM table; the site subject "
             "IDs of the BraTS-PTG metadata; all time points of each BraTS patient; persons linked through a shared site "
             "patient).", "", "| set | examinations | patients | centres | per centre |", "|---|---|---|---|---|"] + \
            [f"| {r.set} | {r.examinations} | {r.patients} | {r.centres} | {r.per_centre} |" for r in S.itertuples()] + \
            ["", "## Completeness of the removal", ""] + [f"- {k}: **{v}**" for k, v in checks.items()] + \
            ["", f"**{'REMOVAL COMPLETE for every identified ALPTDG / UCSD-PTGBM person' if ok else 'REMOVAL INCOMPLETE: see above'}**",
             "", f"Caveat: {len(unk)} remaining UCSD examinations ({unk.brats_patient.nunique()} BraTS patients; "
             f"{', '.join(f'{k} {v}' for k, v in unk.set.value_counts().items())}) have no site subject ID in the "
             "metadata and are not in the UCSD-PTGBM table, so it cannot be proven that none of them belongs to a "
             "UCSD-PTGBM patient. The conservative rows remove the whole UCSD site; that version is complete by "
             "construction and is the one proposed for an independent segmentation model.", "",
             "Note: the remaining Missouri cases are likely the MU-Glioma-Post collection (University of Missouri): an "
             "external cohort drawn from it would overlap with these training data (Part C.2).",
             f"Per-case list: {O / 'brats2024_cases_removal.csv'}"]
    (O / "PART_C1.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
