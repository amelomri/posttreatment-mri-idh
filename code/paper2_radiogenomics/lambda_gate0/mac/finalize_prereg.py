"""Part A step 8 (Mac): fill the placeholders of PREREGISTRATION.md with the frozen split, the duplicate decisions,
the final counts and the date and time. Refuses if a placeholder is missing (already filled) or a value is unknown.

  python finalize_prereg.py --run <results folder> --split <final split folder> --feas <feasibility_v6 folder>"""
import argparse
import datetime
import json
from pathlib import Path

import pandas as pd
import yaml

KIT = Path(__file__).resolve().parents[1]
PREREG = Path(__file__).resolve().parents[2] / "PREREGISTRATION.md"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--feas", required=True)
    ap.add_argument("--prereg", default=str(PREREG))
    a = ap.parse_args()
    O = Path(a.run) / "outputs"
    F = json.loads((O / "split/FINAL.json").read_text())
    sha = F["splits_json_sha256"]
    P = pd.read_csv(O / "duplicates/pairs.csv")
    res = {frozenset(r["pair"]): r["decision"] for r in (yaml.safe_load((KIT / "configs/duplicate_resolutions.yaml")
                                                                        .read_text()) or {}).get("resolutions", [])}
    P["decision"] = [res.get(frozenset((r.key_a, r.key_b)),
                             "uncertain, kept linked" if str(r.decision).startswith("uncertain") else r.decision)
                     for r in P.itertuples()]
    T = pd.read_csv(Path(a.feas) / "appendix_b_A1_A10_v6.csv", dtype=str).set_index("row")
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")

    def dec(r):
        return f"{r.key_a.split(':')[1].replace('UCSF-PDGM-', 'PDGM-')} / {r.key_b.split(':')[1].replace('UCSF-PDGM-', 'PDGM-')} " \
               f"{r.decision} (S = {r.S:.3f})"
    aa = "; ".join(dec(r) for r in P[P.type == "AA"].itertuples())
    pp = P[P.type == "PP"]
    pa = P[P.type == "PA"]
    cnt = lambda d: ", ".join(f"{v} {k}" for k, v in d.decision.value_counts().items())  # noqa: E731
    dup = (f"ALPTDG {aa}. PDGM-PDGM links of the 11 groups ({len(pp)}): {cnt(pp)}. PDGM-ALPTDG clinical candidates "
           f"({len(pa)}): {cnt(pa)}. Split {F['version']}; details in the run's reports/03_duplicates.md and "
           f"duplicates/pairs.csv.")
    g = lambda r: f"{T.loc[r, 'unique_patients']} ({T.loc[r, 'idh_mutant']} / {T.loc[r, 'idh_wildtype']})"  # noqa: E731
    counts = (f"ALPTDG with documented IDH {g('ALL')}: development {g('A1')}, held-out {g('A2')}; PDGM {g('A4')} "
              f"({T.loc['A4', 'note']}); verified pre/post pairs {T.loc['A6', 'unique_patients']} "
              f"({T.loc['A6', 'note']}); UCSD-PTGBM external {g('A10')}; RQ3 combined {T.loc['A8', 'unique_patients']} "
              f"({T.loc['A8', 'note']}). IDH-mutant / IDH-wildtype; source: appendix_b_A1_A10_v6.csv.")
    n_dev = f"{T.loc['A1', 'unique_patients']} patients, {T.loc['A1', 'idh_mutant']} IDH-mutant / {T.loc['A1', 'idh_wildtype']} IDH-wildtype"
    s = Path(a.prereg).read_text()
    rep = {"[[DATE_TIME_FIXED]]": stamp, "[[FINAL_SPLIT_SHA256]]": f"`{sha}`", "[[DUPLICATES]]": dup,
           "[[COUNTS]]": counts, "[[N_DEV]]": n_dev,
           "Date fixed: ____________  (commit or copy this file with the date in the name)":
               f"Date fixed: {stamp} (Gate 0, protocol v6; frozen dated read-only copy in preregistration_frozen/, SHA-256 in the lock file)",
           "SHA-256 of splits.json: ____________": f"SHA-256 of splits.json (final, {F['version']}): {sha}",
           "Number of held-out patients: ____ (of which PDGM+ALPTDG paired: ____)":
               f"Number of held-out patients: {F['heldout_patients']} (of which PDGM+ALPTDG paired: {F['n_heldout_pairs']})"}
    missing = [k for k in rep if k not in s]
    if missing:
        raise SystemExit(f"placeholders not found (already filled?): {missing}")
    for k, v in rep.items():
        s = s.replace(k, v)
    Path(a.prereg).write_text(s)
    print(f"PREREGISTRATION.md filled: {stamp}; split {sha}")
    print(f"  duplicates: {dup}")
    print(f"  counts: {counts}")


if __name__ == "__main__":
    main()
