"""Step 3c: freeze the final split and check it for leakage (protocol v6, Sections 4 and 5.2). Labels are not used.

  python -m g0.leakcheck split     after g0.resplit: checks the CURRENT split and freezes it (outputs/split/FINAL.json)
  python -m g0.leakcheck tables    after g0.tables: no held-out or excluded patient in any table Gate 0 reads

split checks
  - no patient in two partitions (fold0-4 / held-out)
  - every mapping-sheet link and every suspected link kept after the duplicate check joins scans of ONE patient
  - all ALPTDG scans matched to one BraTS 2024 patient (Dice matching of 2026-11-27) belong to one patient
  - every PDGM identifier linked to a held-out ALPTDG identifier (mapping sheet, or suspected link, even one rejected
    by the image check) is outside the development folds
  - counts: ALPTDG development / held-out patients by IDH status, per fold; verified pre/post pairs in the held-out set
tables checks
  - the *_dev tables (features, age, strata, labels) hold development-fold patients only, no scan of a held-out patient,
    no PDGM identifier linked to a held-out ALPTDG patient
  - PID1533 keeps its inferred 1p/19q label (protocol v6, Section 4)"""
import json
import sys

import pandas as pd

from .common import ALP, INPUTS, PDGM, md_table, now, out, sha256, split_dir, write_md

DICE = INPUTS / "datacheck/alptdg_brats_dice.csv"
DICE_THR = 0.99


def load_split(sd):
    sp = json.loads((sd / "splits.json").read_text())
    man = pd.read_csv(sd / "manifest.csv", dtype={"patient_key": str})
    pat = pd.read_csv(sd / "patients.csv")
    links = pd.read_csv(sd / "patient_links.csv", dtype=str)
    sus = pd.read_csv(sd / "suspected_links.csv", dtype=str)
    return sp, man, pat, links, sus


def partition_of(sp):
    w = {p: "heldout" for p in sp["heldout"]}
    for k, f in enumerate(sp["folds"]):
        for p in f:
            w[p] = f"fold{k}" if p not in w else "TWO_PARTITIONS"
    return w


def split_checks():
    sd = split_dir()
    sp, man, pat, links, sus = load_split(sd)
    where = partition_of(sp)
    key2pid = dict(zip(man.cohort + ":" + man.patient_key.astype(str), man.patient_id))
    C, bad = {}, {}
    allp = sp["heldout"] + [p for f in sp["folds"] for p in f]
    C["no_patient_in_two_partitions"] = len(allp) == len(set(allp))
    # links: one patient
    pairs = [(f"{PDGM}:{r.pdgm_key}", f"{ALP}:{r.alptdg_key}", "mapping") for r in links.itertuples()] + \
            [(r.key_a, r.key_b, "suspected (kept)") for r in sus.itertuples()]
    split_links = [(a, b, t) for a, b, t in pairs if a in key2pid and b in key2pid and key2pid[a] != key2pid[b]]
    C["linked_and_kept_suspected_pairs_are_one_patient"] = not split_links
    bad["links_split"] = split_links
    # BraTS identity
    if DICE.exists():
        D = pd.read_csv(DICE, dtype={"patient": str})
        D = D[D.best_dice_wt >= DICE_THR].copy()
        D["brats_patient"] = D.best.str.rsplit("-", n=1).str[0]
        sid2pid = dict(zip(man.scan_id.str.split("__").str[1], man.patient_id))
        D["pid"] = D.scan.map(sid2pid)
        multi = D.groupby("brats_patient").pid.nunique()
        viol = multi[multi > 1]
        C["one_patient_per_brats_patient"] = len(viol) == 0
        bad["brats_patient_split"] = [(b, sorted(D[D.brats_patient == b].scan)) for b in viol.index]
        n_brats = int(D.brats_patient.nunique())
    else:
        C["one_patient_per_brats_patient"] = False
        bad["brats_patient_split"] = [f"missing {DICE}"]
        n_brats = 0
    # PDGM linked to held-out ALPTDG, every link ever proposed (mapping + all suspected, incl. rejected)
    from .common import FROZEN
    sus_all = pd.read_csv(FROZEN / "suspected_links.csv", dtype=str)
    ever = [(f"{PDGM}:{r.pdgm_key}", f"{ALP}:{r.alptdg_key}") for r in links.itertuples()]
    for r in sus_all.itertuples():
        a, b = sorted([r.key_a, r.key_b], key=lambda k: not k.startswith(PDGM))
        if a.startswith(PDGM) and b.startswith(ALP):
            ever.append((a, b))
    linked_held = sorted({a for a, b in ever if where.get(key2pid.get(b)) == "heldout"})
    in_dev = [k for k in linked_held if str(where.get(key2pid.get(k), "excluded")).startswith("fold")]
    C["no_pdgm_linked_to_heldout_alptdg_in_development"] = not in_dev
    bad["pdgm_linked_to_heldout_in_development"] = in_dev
    # counts
    pat["partition"] = pat.patient_id.map(where).fillna("excluded")
    alp = pat[pat.cohorts.str.contains(ALP) & (pat.partition != "excluded")]
    pdg = pat[pat.cohorts.str.contains(PDGM) & (pat.partition != "excluded")]
    def cnt(df):
        return f"{len(df)} ({int((df.idh == 'mutant').sum())} / {int((df.idh == 'wildtype').sum())})"
    dev, held = alp[alp.partition.str.startswith("fold")], alp[alp.partition == "heldout"]
    rows = [dict(set="ALPTDG development", patients=cnt(dev)), dict(set="ALPTDG held-out", patients=cnt(held))] + \
           [dict(set=f"ALPTDG fold{k}", patients=cnt(dev[dev.partition == f"fold{k}"])) for k in range(5)] + \
           [dict(set="PDGM development", patients=cnt(pdg[pdg.partition.str.startswith("fold")])),
            dict(set="PDGM held-out", patients=cnt(pdg[pdg.partition == "heldout"]))]
    both = pat[(pat.cohort_group == "both") & (pat.partition != "excluded")]
    rows += [dict(set="verified pre/post pairs, development", patients=cnt(both[both.partition.str.startswith("fold")])),
             dict(set="verified pre/post pairs, held-out", patients=cnt(both[both.partition == "heldout"]))]
    sizes = dev.partition.value_counts()
    C["alptdg_fold_sizes_37_to_39"] = bool(sizes.min() >= 37 and sizes.max() <= 39)   # protocol v6, Section 4
    ok = all(v for k, v in C.items() if k != "alptdg_fold_sizes_37_to_39")
    h = sha256(sd / "splits.json")
    final = dict(split_folder=str(sd), splits_json_sha256=h, frozen=now(), checks=C, passed=ok,
                 version="v2 (after the duplicate check)" if "split/v2" in str(sd) else "v1 (unchanged)",
                 alptdg_development=cnt(dev), alptdg_heldout=cnt(held),
                 pdgm_linked_to_heldout_alptdg=linked_held, n_heldout_pairs=int((both.partition == "heldout").sum()),
                 heldout_patients=len(sp["heldout"]), development_patients=sum(len(f) for f in sp["folds"]))
    out("split/FINAL.json").write_text(json.dumps(final, indent=1))
    write_md(out("reports/03c_split_final.md"), [
        "# 3c. Final split and leak check", "", f"{now()}", f"split: {final['version']} ({sd})",
        f"**SHA-256 of splits.json: {h}**", "", "## Checks", ""] +
        [f"- {k}: **{v}**" + ("" if k != "alptdg_fold_sizes_37_to_39" else " (protocol target; reported, not blocking)")
         for k, v in C.items()] +
        ["", f"BraTS patients checked: {n_brats}. PDGM identifiers linked to a held-out ALPTDG identifier (all kept "
         f"out of the development folds): {len(linked_held)} {linked_held}", "",
         "Problems: " + ("none" if ok else json.dumps({k: v for k, v in bad.items() if v}, default=str)), "",
         "## Patients (IDH-mutant / IDH-wildtype)", ""] + md_table(pd.DataFrame(rows)) +
        ["", f"**{'LEAK CHECK PASSED: split frozen' if ok else 'LEAK CHECK FAILED'}**"])
    return ok


def tables_checks():
    final = json.loads(out("split/FINAL.json").read_text())
    sd = split_dir()
    if sha256(sd / "splits.json") != final["splits_json_sha256"]:
        raise SystemExit("the current split differs from the frozen one (split/FINAL.json)")
    sp, man, pat, links, sus = load_split(sd)
    where = partition_of(sp)
    dev = {p for p, w in where.items() if w.startswith("fold")}
    held = set(sp["heldout"])
    held_scans = set(man[man.patient_id.isin(held)].scan_id)
    linked = {f"{PDGM}__{k.split(':', 1)[1]}" for k in final["pdgm_linked_to_heldout_alptdg"]}
    T = out("tables")
    C, info = {}, []
    for f in ["pyradiomics_dev", "volumetric_dev", "age_dev", "strata_dev", "labels_dev"]:
        df = pd.read_parquet(T / f"{f}.parquet")
        pids = set(df.patient_id)
        C[f"{f}: development patients only"] = pids <= dev
        C[f"{f}: no held-out patient"] = not (pids & held)
        if "scan_id" in df:
            C[f"{f}: no scan of a held-out patient"] = not (set(df.scan_id) & held_scans)
            C[f"{f}: no PDGM scan linked to a held-out ALPTDG patient"] = not (set(df.scan_id) & linked)
        info.append(dict(table=f, rows=len(df), patients=len(pids)))
    lab = pd.read_parquet(T / "labels_dev.parquet")
    C["labels_dev: every patient has a documented binary IDH"] = bool((lab.idh_binary >= 0).all())
    k45 = man[man.patient_key == "PID1533"].patient_id
    if len(k45) and k45.iloc[0] in set(lab.patient_id):
        C["PID1533 1p/19q provenance = inferred"] = \
            lab.set_index("patient_id").loc[k45.iloc[0], "codel_provenance"] == "inferred"
    ok = all(C.values())
    out("reports/05b_leakcheck_tables.json").write_text(json.dumps({k: bool(v) for k, v in C.items()}, indent=1))
    write_md(out("reports/05b_leakcheck_tables.md"), [
        "# 5b. Leak check of the Gate 0 input tables", "", now(), f"split SHA-256 {final['splits_json_sha256']}", ""] +
        [f"- {k}: **{bool(v)}**" for k, v in C.items()] + [""] + md_table(pd.DataFrame(info)) +
        ["", f"**{'OK' if ok else 'FAILED'}**"])
    return ok


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "split"
    ok = split_checks() if what == "split" else tables_checks()
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
