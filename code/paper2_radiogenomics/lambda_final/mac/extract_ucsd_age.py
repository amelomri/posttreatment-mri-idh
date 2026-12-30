"""Mac only (decision of the investigator, 11 Dec 2026 08:20, DECISIONS_LOG.md): ID + age of every UCSD-PTGBM time
point from the frozen clinical table into UCSD_age_only.csv. Only the header row is read to find the two columns; then
only these two columns are read. No other column is printed, read or saved. The xlsx never goes to Lambda.

  ~/venvs/gate0/bin/python -I extract_ucsd_age.py <out folder>     -> <out>/UCSD_age_only.csv (+ its SHA-256 printed)
"""
import csv
import hashlib
import sys
from pathlib import Path

from openpyxl import load_workbook

FROZEN = Path.home() / "paper2_radiogenomics/data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx"
FROZEN_SHA = "bbf40bbdd289266924869052806de4d7e8fc9ee73286cdc0cc066672ef5bb51d"
SHEET = "Cinical info"                       # [sic], configs/cohorts.yaml
ID_COL, AGE_COL = "ID", "Patient's Age"      # configs/cohorts.yaml key_col; ~/paper2_datacheck/appendix_b/extras.py


def main():
    out = Path(sys.argv[1])
    if hashlib.sha256(FROZEN.read_bytes()).hexdigest() != FROZEN_SHA:
        sys.exit("the frozen clinical table differs from its SHA-256: nothing read")
    wb = load_workbook(FROZEN, read_only=True, data_only=True)
    ws = wb[SHEET]
    head = [str(h).strip() if h is not None else "" for h in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    if head.count(ID_COL) != 1 or head.count(AGE_COL) != 1:
        wb.close()
        sys.exit(f"'{ID_COL}' or '{AGE_COL}' not found exactly once in the header row: stopped, nothing else read")
    ci, ca = head.index(ID_COL) + 1, head.index(AGE_COL) + 1
    ids = [r[0] for r in ws.iter_rows(min_row=2, min_col=ci, max_col=ci, values_only=True)]
    ages = [r[0] for r in ws.iter_rows(min_row=2, min_col=ca, max_col=ca, values_only=True)]
    wb.close()
    rows = []
    for i, a in zip(ids, ages):
        if i is None or not str(i).strip():
            continue
        try:
            a = float(a) if a is not None and str(a).strip() != "" else ""
        except ValueError:
            sys.exit(f"non-numeric age for {i}: stopped")
        rows.append((str(i).strip(), a))
    if len({r[0] for r in rows}) != len(rows):
        sys.exit("duplicate IDs in the table: stopped")
    out.mkdir(parents=True, exist_ok=True)
    f = out / "UCSD_age_only.csv"
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ID", "age"])
        w.writerows(rows)
    f.chmod(0o444)
    sha = hashlib.sha256(f.read_bytes()).hexdigest()
    n_missing = sum(1 for r in rows if r[1] == "")
    print(f"{f}: {len(rows)} time points, {n_missing} without age; columns read: '{ID_COL}' (col {ci}), "
          f"'{AGE_COL}' (col {ca}); SHA-256 {sha}")


if __name__ == "__main__":
    main()
