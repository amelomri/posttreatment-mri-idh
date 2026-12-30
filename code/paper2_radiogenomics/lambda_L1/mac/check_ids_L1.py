"""Mac: compare the IDs of the downloaded UCSD-PTGBM files (manifest_*.tsv of an L1 run) with the frozen clinical
table. ONLY its two ID columns are read (A "ID", B "BraTS ID"); the header of these two columns is checked first and
no other column is read. No label is read.

  ~/venvs/gate0/bin/python -I check_ids_L1.py <L1 run folder on the Mac>      -> <run folder>/ID_CHECK.md

Coverage of a table time point: its UCSD-PTGBM ID is in the images and segmentations package, or its BraTS ID is in
the BraTS-GLI 2024 test package.
"""
import csv
import hashlib
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

FROZEN = Path.home() / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
FROZEN_SHA = "bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d"
SHEET = "Cinical info"                                     # [sic], configs/cohorts.yaml
EXPECTED = dict(patients=178, timepoints=243)              # TCIA page and DATA.md


def read_manifest(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    run = Path(sys.argv[1])
    if hashlib.sha256(FROZEN.read_bytes()).hexdigest() != FROZEN_SHA:
        sys.exit(f"the frozen clinical table differs from its SHA-256 ({FROZEN}): nothing read")
    wb = load_workbook(FROZEN, read_only=True, data_only=True)
    rows = wb[SHEET].iter_rows(min_col=1, max_col=2, values_only=True)
    head = next(rows)
    if tuple(str(h).strip() for h in head) != ("ID", "BraTS ID"):
        sys.exit(f"columns A-B are not ('ID', 'BraTS ID') but {head}: stopped, nothing else read")
    table = [(str(a).strip(), str(b).strip() if b is not None else "") for a, b in rows if a is not None]
    wb.close()
    tp_tab = {a for a, _ in table}
    pat_tab = {re.match(r"UCSD-PTGBM-\d{4}", a)[0] for a in tp_tab if re.match(r"UCSD-PTGBM-\d{4}", a)}
    brats_of = {a: b for a, b in table if b}
    ucsd_of_brats = {b: a for a, b in table if b}

    found = {}
    for key in ("images_segmentations", "brats_gli2024_test", "images_segmentations__extracted",
                "brats_gli2024_test__extracted"):
        mf = run / f"manifest_{key}.tsv"
        if mf.exists():
            m = [r for r in read_manifest(mf) if r["kind"] == "nifti"]
            found[key] = dict(ucsd={r["timepoint_id"] for r in m if r["id_scheme"] == "ucsd" and r["timepoint_id"]},
                              ucsd_pat={r["patient_id"] for r in m if r["id_scheme"] == "ucsd"},
                              brats={r["timepoint_id"] for r in m if r["id_scheme"] == "brats" and r["timepoint_id"]},
                              noid=sum(1 for r in m if not r["patient_id"]))
    ucsd_dl = set().union(*(v["ucsd"] for v in found.values())) if found else set()
    brats_dl = set().union(*(v["brats"] for v in found.values())) if found else set()

    via_brats = {ucsd_of_brats[b] for b in brats_dl if b in ucsd_of_brats}
    covered = (tp_tab & ucsd_dl) | via_brats
    both = (tp_tab & ucsd_dl) & via_brats
    missing = sorted(tp_tab - covered)
    extra_ucsd = sorted(ucsd_dl - tp_tab)
    extra_brats = sorted(brats_dl - set(ucsd_of_brats))
    pat_cov = {re.match(r"UCSD-PTGBM-\d{4}", t)[0] for t in covered}

    md = [f"# L1 ID check ({run.name})", "",
          f"Frozen clinical table {FROZEN.name} (SHA-256 {FROZEN_SHA[:16]}…, verified); columns A-B only "
          f"(ID, BraTS ID); no other column read.", "",
          "| quantity | value |", "|---|---|",
          f"| table: time points / patients / with a BraTS ID | {len(tp_tab)} / {len(pat_tab)} / {len(brats_of)} |",
          f"| expected (TCIA page) | {EXPECTED['timepoints']} / {EXPECTED['patients']} |"]
    for k, v in found.items():
        md.append(f"| {k}: UCSD time points / UCSD patients / BraTS time points / NIfTI files without an ID | "
                  f"{len(v['ucsd'])} / {len(v['ucsd_pat'])} / {len(v['brats'])} / {v['noid']} |")
    md += [f"| table time points covered (UCSD ID downloaded, or BraTS ID downloaded) | {len(covered)} of {len(tp_tab)} |",
           f"| table patients covered | {len(pat_cov)} of {len(pat_tab)} |",
           f"| time points in both packages | {len(both)} |",
           f"| table time points NOT covered | {len(missing)} |",
           f"| downloaded UCSD IDs not in the table | {len(extra_ucsd)} |",
           f"| downloaded BraTS IDs not in the table | {len(extra_brats)} |", ""]
    for title, lst in (("Table time points not covered", missing), ("Downloaded UCSD IDs not in the table", extra_ucsd),
                       ("Downloaded BraTS IDs not in the table", extra_brats),
                       ("Time points in both packages", sorted(both))):
        if lst:
            md += [f"## {title} ({len(lst)})", "", ", ".join(lst[:300]), ""]
    ok = not missing and not extra_ucsd and not extra_brats and len(tp_tab) == EXPECTED["timepoints"]
    md += [f"**Result: {'PASS' if ok else 'CHECK'}** (PASS = every table time point downloaded, no unknown ID, "
           f"{EXPECTED['timepoints']} time points in the table)."]
    (run / "ID_CHECK.md").write_text("\n".join(md) + "\n")
    print("\n".join(md[4:14]))
    print(f"Result: {'PASS' if ok else 'CHECK'}")


if __name__ == "__main__":
    main()
