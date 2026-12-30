"""Patient list, held-out set and 5-fold split at the patient level (Data, Splits).

1. One unified patient_id per patient over all cohorts: UCSF-PDGM and UCSF-ALPTDG keys of the same patient are merged
   through work/patient_links.csv (columns: pdgm_key, alptdg_key), and suspected duplicates (work/suspected_links.csv,
   written by audit.py dups and brats_overlap.py) are merged too, so that they stay in one fold.
2. Subtype per patient (labels.py); the genotype must agree over the patient's scans, conflicts are excluded and listed.
3. Held-out set: 20% of the UCSF patients, stratified by subtype, cohort group (PDGM only / ALPTDG only / both) and
   paired status. 4. Five folds over the remaining UCSF patients, same strata. All scans of a patient stay together.
External cohorts (UCSD-PTGBM, LUMIERE) are test-only. splits.json is frozen: it is not overwritten without --force.

Run:  python -m radiogenomics.splits
"""
import argparse
import datetime
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold, train_test_split

from .io_utils import load_yaml, paths, read_json, sha256, write_json
from .labels import parse_codel, parse_idh, subtype

UCSF = {"UCSF-PDGM", "UCSF-ALPTDG"}


class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def build_patients(man, links, suspected=None):
    """suspected: pairs of cohort:key (audit.py dups, brats_overlap.py) that may be one person under two IDs. They are
    merged like links (same fold: no leakage) but do not make a patient "paired": cohort_group "both" (E3) needs a
    link of the mapping sheet; a PDGM + ALPTDG patient joined only by a suspected pair is "both_suspected"."""
    uf, uf_sheet = UnionFind(), UnionFind()
    keys = (man.cohort + ":" + man.patient_key.astype(str)).tolist()
    for k in keys:
        uf.find(k)
        uf_sheet.find(k)
    for _, r in links.iterrows():
        uf.union(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}")
        uf_sheet.union(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}")
    for _, r in (suspected if suspected is not None else pd.DataFrame(columns=["key_a", "key_b"])).iterrows():
        if r.key_a in uf.p and r.key_b in uf.p:
            uf.union(r.key_a, r.key_b)
    roots = sorted({uf.find(k) for k in keys})
    pid = {r: f"P{i + 1:04d}" for i, r in enumerate(roots)}
    man = man.copy()
    man["patient_id"] = [pid[uf.find(k)] for k in keys]

    rows, conflicts = [], []
    for p, g in man.groupby("patient_id"):
        idh = {parse_idh(v) for v in g.idh} - {None}
        cod = {parse_codel(v) for v in g.codel} - {None}
        if len(idh) > 1 or len(cod) > 1:
            conflicts.append((p, sorted(g.scan_id), sorted(idh), sorted(cod)))
            continue
        cls, _ = subtype(next(iter(idh), None), next(iter(cod), None))
        cohorts = sorted(set(g.cohort))
        group = cohorts[0]
        if UCSF <= set(cohorts):
            k = (g.cohort + ":" + g.patient_key.astype(str))
            pd_roots = {uf_sheet.find(x) for x in k[g.cohort == "UCSF-PDGM"]}
            al_roots = {uf_sheet.find(x) for x in k[g.cohort == "UCSF-ALPTDG"]}
            group = "both" if pd_roots & al_roots else "both_suspected"
        n_ucsf = int(g.cohort.isin(UCSF).sum())
        rows.append(dict(patient_id=p, cohorts="+".join(cohorts), cohort_group=group, n_scans=len(g),
                         paired=int(n_ucsf >= 2), subtype=-2 if cls is None else cls,
                         idh=next(iter(idh), ""), codel=next(iter(cod), "")))
    return man, pd.DataFrame(rows), conflicts


def strata(df, keys, min_count):
    """stratum per patient; strata with fewer than min_count patients become "<subtype>|rare"; a rare group that is
    still too small (e.g. one suspected-duplicate patient) joins the largest stratum of the same subtype"""
    s = df[keys].astype(str).agg("|".join, axis=1)
    c = Counter(s)
    s = s.where(s.map(c) >= min_count, df["subtype"].astype(str) + "|rare")
    c = Counter(s)
    for i in s.index[s.map(c) < min_count]:
        same = [k for k, v in c.items() if k.split("|")[0] == str(df.at[i, "subtype"]) and v >= min_count]
        if same:
            s.at[i] = max(same, key=c.get)
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="overwrite an existing (frozen) splits.json")
    a = ap.parse_args()
    P = paths()
    E = load_yaml("experiments.yaml")["splits"]
    out = Path(P["work"]["splits"])
    if out.exists() and not a.force:
        raise SystemExit(f"{out} exists and is frozen (held-out set fixed before training). Use --force only if no "
                         "model has been trained yet.")
    man = pd.read_csv(P["work"]["manifest"])
    links = pd.read_csv(P["work"]["links"]) if Path(P["work"]["links"]).exists() else pd.DataFrame(
        columns=["pdgm_key", "alptdg_key"])
    sus_file = Path(P["work"]["links"]).with_name("suspected_links.csv")
    sus = pd.read_csv(sus_file, dtype=str) if sus_file.exists() else pd.DataFrame(columns=["key_a", "key_b", "reason"])
    if len(sus):
        print(f"suspected duplicate patients merged (same fold, not 'paired'): {len(sus)} pairs from {sus_file}")
    man, pat, conflicts = build_patients(man, links, sus)
    for c in conflicts:
        print("genotype conflict, patient excluded:", c)
    pat = pat.copy()
    ucsf = pat[pat.cohorts.str.contains("UCSF") & (pat.subtype > -2)]
    keys = ["subtype", "cohort_group", "paired"]
    seed = int(E["seed"])
    s = strata(ucsf, keys, min_count=2)
    train_ids, held_ids = train_test_split(ucsf.patient_id.values, test_size=E["heldout_fraction"], stratify=s.values,
                                           random_state=seed)
    rest = ucsf[ucsf.patient_id.isin(train_ids)].reset_index(drop=True)
    s2 = strata(rest, keys, min_count=E["n_folds"])
    folds = [[] for _ in range(E["n_folds"])]
    skf = StratifiedKFold(E["n_folds"], shuffle=True, random_state=seed)
    for k, (_, te) in enumerate(skf.split(rest.patient_id, s2)):
        folds[k] = sorted(rest.patient_id.iloc[te].tolist())
    external = sorted(pat[~pat.cohorts.str.contains("UCSF") & (pat.subtype > -2)].patient_id)
    pat["split"] = "excluded"
    pat.loc[pat.patient_id.isin(held_ids), "split"] = "heldout"
    for k, f in enumerate(folds):
        pat.loc[pat.patient_id.isin(f), "split"] = f"fold{k}"
    pat.loc[pat.patient_id.isin(external), "split"] = "external"

    Path(P["work"]["patients"]).parent.mkdir(parents=True, exist_ok=True)
    pat.to_csv(P["work"]["patients"], index=False)
    man.to_csv(P["work"]["manifest"], index=False)  # adds patient_id to the manifest
    write_json(dict(created=datetime.datetime.now().isoformat(timespec="seconds"), seed=seed,
                    manifest_sha256=sha256(P["work"]["manifest"]), heldout=sorted(held_ids), folds=folds,
                    external=external, excluded_conflicts=[c[0] for c in conflicts],
                    suspected_duplicates_merged=sus[["key_a", "key_b"]].values.tolist()), out)
    print(pat.groupby(["split", "cohort_group", "subtype"]).size().to_string())
    both = pat[pat.cohort_group == "both"]
    print(f"paired PDGM+ALPTDG patients: {len(both)}, of which held out: {(both.split == 'heldout').sum()}")


def scans_for(split_names, cohorts, paired_only=False):
    """scan rows of the manifest whose patient is in the given splits ('heldout', 'fold0'.., 'external', 'all')"""
    P = paths()
    man = pd.read_csv(P["work"]["manifest"])
    pat = pd.read_csv(P["work"]["patients"])
    if "all" not in split_names:
        pat = pat[pat.split.isin(split_names)]
    if paired_only:
        pat = pat[pat.cohort_group == "both"]
    return man[man.patient_id.isin(pat.patient_id) & man.cohort.isin(cohorts)].reset_index(drop=True)


def fold_splits(fold):
    """training and validation split names for training fold `fold` (the held-out set is never included)"""
    sp = read_json(paths()["work"]["splits"])
    n = len(sp["folds"])
    return [f"fold{k}" for k in range(n) if k != fold], [f"fold{fold}"]


if __name__ == "__main__":
    np.set_printoptions(linewidth=150)
    main()
