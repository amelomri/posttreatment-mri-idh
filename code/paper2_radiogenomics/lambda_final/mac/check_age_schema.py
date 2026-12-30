"""Mac only (decision of 11 Dec 2026 08:20, condition 3): reads the SCHEMA (column names) of
LOCKED_heldout_age.parquet, no row. Exit 0 only if every column is in the label-free set; otherwise exit 2 and nothing
is read.
  ~/venvs/gate12/bin/python -I check_age_schema.py <LOCKED_heldout_age.parquet>"""
import sys

import pyarrow.parquet as pq

ALLOWED = {"scan_id", "patient_id", "cohort", "timepoint", "split", "age", "pyradiomics_version", "config_hash"}

names = pq.read_schema(sys.argv[1]).names
extra = [n for n in names if n not in ALLOWED]
print("columns:", names)
if extra:
    print("STOP: columns outside the label-free set:", extra)
    sys.exit(2)
print("schema OK: label-free columns only")
