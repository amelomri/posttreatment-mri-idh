"""Manifest of all scans (Data) from configs/cohorts.yaml: one row per scan with the four sequences, the expert and
brain masks, the label map of the expert mask, patient key, time point, genotype fields and the clinical fields of
clinical.extra / clinical.scan_table (sex, age, survival, MGMT index, extent of resection: duplicate-patient check in
audit.py, demographics table). Also writes
work/patient_links.csv (UCSF-PDGM <-> UCSF-ALPTDG) from the ALPTDG mapping sheet (clinical.pdgm_links) or a PDGM ID
column (clinical.pdgm_col); a hand-made links file is never overwritten. Stops with a clear message on any VERIFY entry or missing file / column.

Run:  python -m radiogenomics.cohorts
"""
import re
from pathlib import Path

import pandas as pd

from .io_utils import load_yaml, paths, rel_to_data_root
from .labels import resolve

SEQ = ["t1n", "t1c", "t2w", "t2f"]


def _check(cfg, name, path=()):
    """raise on any VERIFY left in the cohort configuration"""
    if isinstance(cfg, dict):
        for k, v in cfg.items():
            _check(v, name, path + (k,))
    elif isinstance(cfg, list):
        for v in cfg:
            _check(v, name, path)
    elif isinstance(cfg, str) and cfg.startswith("VERIFY"):
        raise SystemExit(f"{name}: configs/cohorts.yaml entry {'.'.join(path)} is still VERIFY; fill it in from the "
                         "downloaded files (see DATA.md)")


def _key(v, c):
    """normalised patient key (e.g. PID1494 -> PID1494)"""
    s = str(v).strip()
    if c.get("key_regex"):
        m = re.search(c["key_regex"], s)
        if m:
            return c["key_format"].format(int(m.group(1)))
    return s


def _find(folder, candidates, case):
    for pat in candidates or []:
        p = folder / pat.format(case=case)
        if p.exists():
            return str(p)
    return ""


def read_clinical(c, root):
    k = c["clinical"]
    f = Path(root) / k["file"]
    if not f.exists():
        raise SystemExit(f"clinical table not found: {f}")
    if f.suffix in (".xlsx", ".xls"):
        df = pd.read_excel(f, sheet_name=k.get("sheet") or 0)
    else:
        df = pd.read_csv(f, encoding=k.get("encoding", "utf-8"))
    df.columns = [str(x).strip() for x in df.columns]
    need = [k[x] for x in ("key_col", "diagnosis_col", "idh_col", "codel_col", "mgmt_col", "grade_col", "brats_col",
                           "pdgm_col") if k.get(x)] + list((k.get("extra") or {}).values())
    miss = [x for x in need if x not in df.columns]
    if miss:
        raise SystemExit(f"{f.name}: columns {miss} not found; available: {list(df.columns)}")
    if k.get("drop_key_regex"):
        df = df[~df[k["key_col"]].astype(str).str.contains(k["drop_key_regex"], regex=True)]
    df["_key"] = [_key(v, c) if k.get("key_level", "patient") == "patient" else str(v).strip()
                  for v in df[k["key_col"]]]
    if df["_key"].duplicated().any():
        raise SystemExit(f"{f.name}: duplicated keys {df['_key'][df['_key'].duplicated()].tolist()[:5]}")
    return df.set_index("_key")


def read_scan_table(c, root):
    """optional per-scan table (clinical.scan_table: file (default: the clinical file), sheet, key_col = the case name,
    extra = {manifest column: table column}), e.g. sex and age at each UCSF-ALPTDG scan"""
    k = c["clinical"].get("scan_table")
    if not k:
        return None
    f = Path(root) / k.get("file", c["clinical"]["file"])
    df = pd.read_excel(f, sheet_name=k["sheet"]) if f.suffix in (".xlsx", ".xls") else pd.read_csv(f)
    df.columns = [str(x).strip() for x in df.columns]
    miss = [x for x in [k["key_col"]] + list(k["extra"].values()) if x not in df.columns]
    if miss:
        raise SystemExit(f"{f.name} sheet {k['sheet']}: columns {miss} not found; available: {list(df.columns)}")
    df["_key"] = df[k["key_col"]].astype(str).str.strip()
    return df.drop_duplicates("_key").set_index("_key")


def cohort_rows(name, c, root):
    _check(c, name)
    root = Path(root)
    if not root.exists():
        raise SystemExit(f"{name}: folder {root} not found (configs/paths.yaml cohort_roots)")
    clin = read_clinical(c, root)
    scan_tab = read_scan_table(c, root)
    k = c["clinical"]
    rows, skipped = [], []
    dirs = sorted(d for d in root.glob(c["case_glob"]) if d.is_dir())
    if c.get("scan_glob"):  # one folder per patient holding several scans: one scan per file matching scan_glob
        suffix = c["scan_glob"].split("*")[-1]          # scan name = file name without this fixed suffix
        if any(ch in suffix for ch in "?[]"):
            raise SystemExit(f"{name}: scan_glob must end with a fixed suffix after its last '*'")
        items = [(d, f.name[:-len(suffix)]) for d in dirs for f in sorted(d.glob(c["scan_glob"]))]
    else:                   # one folder per scan
        items = [(d, d.name) for d in dirs]
    for d, scan in items:
        m = re.match(c["case_regex"], scan)
        if not m:
            skipped.append((scan, "name does not match case_regex"))
            continue
        g = m.groupdict()
        case, tp = g["case"], g.get("timepoint") or ""
        if c.get("exclude_timepoint_regex") and tp and re.search(c["exclude_timepoint_regex"], tp):
            skipped.append((scan, "excluded time point"))
            continue
        patient = _key(g.get("patient") or case, c)
        r = dict(cohort=name, scan_id=f"{name}__{case}", patient_key=patient, timepoint=tp, case_dir=str(d))
        for s in SEQ:
            r[s] = _find(d, c["sequences"][s], case)
        if not all(r[s] for s in SEQ):
            skipped.append((scan, f"missing sequences {[s for s in SEQ if not r[s]]}"))
            continue
        r["expert_mask"] = _find(d, c.get("expert_mask"), case)
        r["brain_mask"] = _find(d, c.get("brain_mask"), case)
        r["label_map"] = c.get("label_map", "")
        ck = patient if k.get("key_level", "patient") == "patient" else case
        if ck in clin.index:
            x = clin.loc[ck]
            get = lambda col: x[k[col]] if k.get(col) else None  # noqa: E731
            r.update(diagnosis=get("diagnosis_col"), idh_raw=get("idh_col"), codel_raw=get("codel_col"),
                     mgmt=get("mgmt_col"), grade=get("grade_col"), brats_id=get("brats_col"),
                     pdgm_link=get("pdgm_col"))
            r.update({col: x[src] for col, src in (k.get("extra") or {}).items()})   # demographics, survival ...
            idh, cod = resolve(r["diagnosis"], r["idh_raw"], r["codel_raw"])
            r["idh"], r["codel"] = idh or "", cod or ""
        else:
            r.update(idh="", codel="", notes="no clinical row")
        if scan_tab is not None and case in scan_tab.index:
            r.update({col: scan_tab.loc[case, src] for col, src in k["scan_table"]["extra"].items()})
        rows.append(r)
    print(f"{name}: {len(dirs)} folders, {len(items)} candidate scans, {len(rows)} scans, {len(skipped)} skipped")
    for s in skipped[:10]:
        print("   skipped:", s)
    if not rows and dirs:
        print("   first folder names:", [d.name for d in dirs[:10]], "| first candidate scans:",
              [n for _, n in items[:10]])
    return rows, skipped


def links_from_sheet(c, C, root):
    """PDGM <-> ALPTDG links from a separate table or sheet (clinical.pdgm_links: file (default: the clinical file),
    sheet, alptdg_col, pdgm_col); keys normalised like the cohorts' patient keys"""
    k = c["clinical"]["pdgm_links"]
    f = Path(root) / k.get("file", c["clinical"]["file"])
    df = pd.read_excel(f, sheet_name=k["sheet"]) if f.suffix in (".xlsx", ".xls") else pd.read_csv(f)
    df.columns = [str(x).strip() for x in df.columns]
    miss = [x for x in (k["alptdg_col"], k["pdgm_col"]) if x not in df.columns]
    if miss:
        raise SystemExit(f"{f.name} sheet {k['sheet']}: columns {miss} not found; available: {list(df.columns)}")
    df = df.dropna(subset=[k["alptdg_col"], k["pdgm_col"]])
    return pd.DataFrame({"pdgm_key": [_key(v, C["UCSF-PDGM"]) for v in df[k["pdgm_col"]]],
                         "alptdg_key": [_key(v, c) for v in df[k["alptdg_col"]]]}).drop_duplicates()


def main():
    P = paths()
    C = load_yaml("cohorts.yaml")
    rows, skipped = [], []
    for name, c in C.items():
        if not c.get("enabled", False):
            continue
        r, s = cohort_rows(name, c, P["cohort_roots"][name])
        rows += r
        skipped += [(name,) + x for x in s]
    man = pd.DataFrame(rows)
    for col in ["case_dir", "expert_mask", "brain_mask"] + SEQ:   # relative to data_root (io_utils.data_file)
        if col in man:
            man[col] = [rel_to_data_root(v) if isinstance(v, str) else v for v in man[col]]
    out = Path(P["work"]["manifest"])
    out.parent.mkdir(parents=True, exist_ok=True)
    man.to_csv(out, index=False)
    pd.DataFrame(skipped, columns=["cohort", "folder", "reason"]).to_csv(out.with_name("manifest_skipped.csv"),
                                                                         index=False)
    links = Path(P["work"]["links"])
    alp = man[(man.cohort == "UCSF-ALPTDG")] if len(man) else man
    a_cfg = C.get("UCSF-ALPTDG", {})
    if not links.exists() and a_cfg.get("enabled") and a_cfg.get("clinical", {}).get("pdgm_links"):
        lk = links_from_sheet(a_cfg, C, P["cohort_roots"]["UCSF-ALPTDG"])
        lk.to_csv(links, index=False)
        multi = lk[lk.pdgm_key.duplicated(keep=False) | lk.alptdg_key.duplicated(keep=False)]
        print(f"PDGM <-> ALPTDG links from the mapping sheet: {len(lk)} pairs"
              + (f"; keys in more than one pair (merged into one patient by step 3): {multi.values.tolist()}"
                 if len(multi) else ""))
    elif not links.exists() and "pdgm_link" in man and alp.pdgm_link.notna().any():
        pd.DataFrame({"pdgm_key": [_key(v, C["UCSF-PDGM"]) for v in alp.pdgm_link.dropna()],
                      "alptdg_key": alp.loc[alp.pdgm_link.notna(), "patient_key"]}).drop_duplicates().to_csv(
            links, index=False)
    print(f"wrote {out} ({len(man)} scans)")
    if len(man):
        print(man.groupby("cohort").agg(scans=("scan_id", "size"), patients=("patient_key", "nunique"),
                                        idh_mutant=("idh", lambda s: (s == "mutant").sum()),
                                        codeleted=("codel", lambda s: (s == "codeleted").sum()),
                                        no_idh=("idh", lambda s: (s == "").sum())).to_string())
    print("PDGM <-> ALPTDG links:", "work/patient_links.csv" if links.exists() else
          "none yet (needed for E3 and for the 62 shared patients; see DATA.md)")


if __name__ == "__main__":
    main()
