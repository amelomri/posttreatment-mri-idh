"""Step 4.1: orientation, spacing and grid of every image and mask; label values of every mask.

  python -m g0.image_checks <ALPTDG|PDGM>
-> reports/04_image_checks_<cohort>.md, image_checks_<cohort>.csv (one row per file), and
   image_check_exclusions_<cohort>.txt (scans that cannot be used: unreadable file or unexpected label values).
Grids that differ inside a scan are not exclusions: extraction resamples onto the T1c grid (logged). All images are
re-oriented to LPS and resampled to 1 mm in the extraction, so both cohorts use the same convention there."""
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import SimpleITK as sitk

from .common import ALP, DATA, FROZEN, JOBS, PDGM, md_table, out, write_md
from .imaging import RCFG, header

COLS = ["t1n", "t1c", "t2w", "t2f", "expert_mask", "brain_mask"]


def one(args):
    sid, cohort, paths = args
    rows, problems = [], []
    ref = None
    for c, p in paths.items():
        if not isinstance(p, str) or not p:
            continue
        try:
            h = header(DATA / p)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{c}: unreadable ({e})")
            continue
        r = dict(scan_id=sid, cohort=cohort, file=c, **{k: str(v) for k, v in h.items()})
        if c == "t1c":
            ref = h
        if c == "expert_mask":
            try:
                a = np.rint(sitk.GetArrayFromImage(sitk.ReadImage(str(DATA / p)))).astype(int)
                vals = sorted(set(np.unique(a).tolist()) - {0})
                r["labels"] = " ".join(map(str, vals))
                allowed = {int(k) for k in RCFG["preprocessing"]["label_maps"][cohort]}
                if set(vals) - allowed:
                    problems.append(f"unexpected label values {sorted(set(vals) - allowed)}")
                if not vals:
                    r["note"] = "empty mask"
            except Exception as e:  # noqa: BLE001
                problems.append(f"mask unreadable ({e})")
        rows.append(r)
    for r in rows:
        r["same_grid_as_t1c"] = ref is not None and all(r[k] == str(ref[k]) for k in ("size", "spacing", "origin",
                                                                                      "direction"))
    return rows, problems


def main(tag):
    cohort = {"ALPTDG": ALP, "PDGM": PDGM}[tag]
    m = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    m = m[m.cohort == cohort]
    jobs = [(r.scan_id, cohort, {c: getattr(r, c) for c in COLS}) for r in m.itertuples()]
    with ProcessPoolExecutor(JOBS) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    rows = [x for r, _ in res for x in r]
    probs = {j[0]: p for j, (_, p) in zip(jobs, res) if p}
    T = pd.DataFrame(rows)
    T.to_csv(out(f"reports/image_checks_{tag}.csv"), index=False)
    out(f"reports/image_check_exclusions_{tag}.txt").write_text(
        "".join(f"{s}\t{'; '.join(p)}\n" for s, p in probs.items()))
    summ = T.groupby("file").agg(orientations=("orientation", lambda s: dict(s.value_counts())),
                                 spacings=("spacing", lambda s: dict(s.value_counts())),
                                 sizes=("size", lambda s: dict(s.value_counts().head(3))),
                                 not_on_t1c_grid=("same_grid_as_t1c", lambda s: int((~s.astype(bool)).sum()))).reset_index()
    lab = T[T.file == "expert_mask"].get("labels", pd.Series(dtype=str)).value_counts().head(8)
    write_md(out(f"reports/04_image_checks_{tag}.md"), [
        f"# 4. Image checks: {cohort}", "", f"scans: {len(m)}; files: {len(T)}", ""] + md_table(summ) + [
        "", "Mask label sets (most frequent):", ""] + [f"- `{k}`: {v}" for k, v in lab.items()] + [
        "", f"Scans that cannot be used (unreadable / unexpected labels): {len(probs)}"] +
        [f"- {s}: {'; '.join(p)}" for s, p in list(probs.items())[:30]] + [
        "", "Convention used for extraction: every image and mask re-oriented to LPS, resampled to 1 mm isotropic, "
        "sequences and masks on the T1c grid (configs/radiomics_gate0.yaml)."])


if __name__ == "__main__":
    main(sys.argv[1])
