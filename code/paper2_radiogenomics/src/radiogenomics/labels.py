"""WHO 2021 subtype targets from IDH and 1p/19q status, including partially labelled cases.

Classes: 0 IDH-wildtype, 1 IDH-mutant 1p/19q-intact (astrocytoma), 2 IDH-mutant 1p/19q-codeleted
(oligodendroglioma). An IDH-wildtype tumour is class 0 whatever its 1p/19q status (WHO 2021 requires IDH mutation for
oligodendroglioma). An IDH-mutant tumour without a 1p/19q result is partially labelled: it is class 1 or 2, which the
loss uses as a set of allowed classes. Cases without IDH status are excluded.
"""
import re

import numpy as np

SUBTYPES = ["IDH-wildtype", "IDH-mutant, 1p/19q-intact", "IDH-mutant, 1p/19q-codeleted"]

_MUT = {"mutant", "mutated", "mut", "positive", "pos", "idh-mutant", "idh mutant", "idh1 mutant", "idh2 mutant", "yes",
        "1", "true", "m"}
_WT = {"wildtype", "wild-type", "wild type", "wt", "negative", "neg", "idh-wildtype", "idh wildtype", "no", "0",
       "false"}
_CODEL = {"codeleted", "co-deleted", "codeletion", "co-deletion", "deleted", "1p/19q codeleted", "yes", "1", "true",
          "positive", "lost", "loss"}
_INTACT = {"intact", "non-codeleted", "not codeleted", "noncodeleted", "no codeletion", "retained", "no", "0", "false",
           "negative", "not deleted"}


def _norm(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    s = str(v).strip().lower()
    return None if s in {"", "nan", "na", "n/a", "unknown", "not tested", "not available", "nd", "-"} else s


def parse_idh(v):
    """values seen: wildtype, Wild type, mutated (NOS), IDH1 p.R132H, IDH1 p.Arg132His, IDH2 p.R172K, Mutant ..."""
    s = _norm(v)
    if s is None:
        return None
    if s in _WT or "wild" in s or "negative" in s:
        return "wildtype"
    if s in _MUT or "mut" in s or "p." in s or re.search(r"r1(32|72)|arg1(32|72)", s):
        return "mutant"
    raise ValueError(f"unrecognised IDH value {v!r}: add it to labels.py")


def parse_codel(v):
    """values seen: intact, Intact, co-deletion, Codeleted. 'relative co-deletion' (partial loss) is not a WHO 2021
    1p/19q codeletion on its own: it returns None, so the integrated WHO 2021 diagnosis decides (parse_who2021)."""
    s = _norm(v)
    if s is None or "relative" in s or "partial" in s:
        return None
    if s in _INTACT or "intact" in s or "non" in s or "not" in s:
        return "intact"
    if s in _CODEL or "codel" in s or "co-del" in s:
        return "codeleted"
    raise ValueError(f"unrecognised 1p/19q value {v!r}: add it to labels.py")


def parse_who2021(v):
    """(idh, codel) from an integrated WHO 2021 diagnosis, e.g. 'Glioblastoma, IDH-wildtype',
    'Astrocytoma, IDH-mutant', 'Astrocytoma, IDH-wildtype', 'Oligodendroglioma, IDH-mutant, 1p/19q-codeleted';
    UCSF-ALPTDG: 'IDH mut Astrocytoma', 'IDH WT Astrocytoma', 'IDH mut NOS' (bare 'Oligodendroglioma' / 'Glioblastoma'
    are left to the IDH and 1p/19q fields);
    (None, None) if the text does not state the IDH status"""
    s = _norm(v)
    if s is None:
        return None, None
    if "oligodendroglioma" in s and ("codel" in s or "idh-mut" in s or "idh mut" in s):
        return "mutant", "codeleted"
    if "idh-wild" in s or "idh wild" in s or "idh-wt" in s or "idh wt" in s:
        return "wildtype", None
    if "idh-mut" in s or "idh mut" in s:
        return "mutant", ("codeleted" if "codel" in s else ("intact" if "astrocytoma" in s else None))
    return None, None


def resolve(diagnosis=None, idh=None, codel=None):
    """genotype of one scan: the integrated WHO 2021 diagnosis first, the separate IDH / 1p/19q fields otherwise.
    IDH unknown but 1p/19q codeleted -> IDH-mutant: under WHO 2021 a whole-arm 1p/19q codeletion defines
    oligodendroglioma, IDH-mutant (it occurs essentially only in IDH-mutant gliomas). UCSF-ALPTDG: 5 patients
    ('Oligodendroglioma', 1p19q codel, IDH empty); state this rule in the paper."""
    d_idh, d_cod = parse_who2021(diagnosis)
    i, c = parse_idh(idh), parse_codel(codel)
    idh_s, cod_s = (d_idh or i), (d_cod or c)
    if idh_s is None and cod_s == "codeleted":
        idh_s = "mutant"
    return idh_s, cod_s


def subtype(idh, codel):
    """(class or -1 if partial, allowed-class vector of 3) or (None, None) if IDH is unknown"""
    if idh is None:
        return None, None
    if idh == "wildtype":
        return 0, np.array([1, 0, 0], np.float32)
    if codel == "intact":
        return 1, np.array([0, 1, 0], np.float32)
    if codel == "codeleted":
        return 2, np.array([0, 0, 1], np.float32)
    return -1, np.array([0, 1, 1], np.float32)
