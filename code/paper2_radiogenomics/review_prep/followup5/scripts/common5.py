"""Shared helpers of follow-up 5 (30 Dec 2026). Read-only: hashes, frozen labels as in follow-up 1/3, stop()."""
import hashlib
import re
import sys
from pathlib import Path

import pandas as pd

H = Path.home()
R = H / "paper2_radiogenomics"
F3 = R / "review_prep/followup3"
sys.path.insert(0, str(F3 / "scripts"))
sys.path.insert(0, str(R / "review_prep/followup/scripts"))
import q3_imaging_only_stability as Q3  # noqa: E402  (follow-up 1, unchanged; imports the frozen phaseb_lib)

PL, S, RAD = Q3.PL, Q3.S, Q3.RAD
PHASEB_LIB = R / "lambda_final/mac/phaseb_lib.py"

# frozen / recorded SHA-256 (REVIEW_PREP_4 SOURCES_4.csv, DECISIONS_LOG.md)
FROZEN = {
    Q3.PRED: "d5d5a4e86cdad682ae7fca38d865d7d968d85ed8811d3be32c90d22e337f152e",
    Q3.REPF: "2559acc2fdec1e8587b8430aa92202769444f851b0d39bd417fb8a33576e5d6d",
    Q3.THRF: "731286b410b9c688bcb18149a9d7bfc24c4ede429275442abed171fcba99133b",
    Q3.PHASEB: "ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954",
    PHASEB_LIB: "6c726fc9696b076074fbad612be499d17e943ad9217d55be876a0c534c07dea5",
    Q3.APPB: "3ea1a64af9e05e364011b9558542257ec30a73e498f125a5497b43a39a75b51c",
}
SOURCES = {}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def stop(msg):
    sys.exit(f"STOP: {msg}")


def src(p, expected=None):
    s = sha(p)
    if expected is not None and s != expected:
        stop(f"SHA-256 of {p} is {s}, expected {expected}")
    SOURCES[str(p).replace(str(H), "~")] = s
    return p


def check_frozen():
    for p, e in FROZEN.items():
        src(p, e)


def followup3_sums():
    return {ln.split()[1].lstrip("./"): ln.split()[0] for ln in (F3 / "SHA256SUMS.txt").read_text().splitlines()
            if ln.strip()}


def labels():
    """the frozen final-evaluation labels exactly as follow-up 1 final_part (held-out ALPTDG; UCSD measured, the
    exclusions of phase_b.py); returns y {patient: 0/1} and the UCSD patient set. Label columns are read by name only."""
    pat = pd.read_csv(Q3.SPLIT, usecols=["patient_id", "idh", "split"])
    hel = pat[(pat.split == "heldout") & pat.idh.isin(["mutant", "wildtype"])]
    excl = re.findall(r'U\.patient_id != "([^"]+)"', Q3.PHASEB.read_text())
    U = pd.read_csv(Q3.APPB, usecols=["patient_id", "idh", "idh_src"])
    U = U[U.idh.isin(["mutant", "wildtype"]) & (U.idh_src == "measured") & ~U.patient_id.isin(excl)]
    yh = {p: int(i == "mutant") for p, i in zip(hel.patient_id, hel.idh)}
    yu = {p: int(i == "mutant") for p, i in zip(U.patient_id, U.idh)}
    src(Q3.SPLIT)
    return {**yh, **yu}, set(yu)
