"""Step 5: volumetric (B1) and PyRadiomics features of every scan of one cohort, expert masks
(settings: configs/radiomics_gate0.yaml). Resumable: one file per scan in outputs/features/parts/<cohort>/.

  python -m g0.extract <ALPTDG|PDGM> [--limit N]
Regions ET, NETC, SNFH, RC, 5 mm ring, whole lesion (project regions.py); sequences T1, T1c, T2, FLAIR,
max(T1c - T1, 0). A region with fewer than 11 voxels: features missing + <region>__absent = 1 (also when PyRadiomics
itself rejects the region, e.g. a single-slice region: listed in the notes as region_rejected).
Scans listed in reports/image_check_exclusions_<cohort>.txt are skipped (reported). Labels are never read here.
Every value is converted to a plain Python number before saving (session-2 bug: numpy float32 is not JSON
serialisable, so every scan failed at the save step). Stops at once if the first 30 scans all fail.
  --scans ID,ID   only these scan IDs (local test)"""
import argparse
import json
import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
import SimpleITK as sitk
import yaml

from .common import ALP, FROZEN, JOBS, PDGM, cfg, cfg_hash, now, out, write_md
from .imaging import RCFG, arr, load_scan

PP = RCFG["preprocessing"]
RG = RCFG["regions"]
CHANNELS = PP["sequences"]


def normalise(seqs, brain):
    b = sitk.GetArrayFromImage(brain) > 0
    z = {}
    for k, im in seqs.items():
        a = sitk.GetArrayFromImage(im).astype(np.float32)
        if PP["normalisation"] == "brain_zscore":
            v = a[b]
            a = (a - v.mean()) / (v.std() + 1e-6)
            a[~b] = 0.0
        z[k] = a
    if PP["normalisation"] == "brain_zscore":
        z["sub"] = np.maximum(z["t1c"] - z["t1n"], 0.0) * b
        z = {k: v * PP["normalize_scale"] for k, v in z.items()}
    else:                                   # PyRadiomics normalises the whole image itself (normalize: true)
        z["sub"] = np.maximum(z["t1c"] - z["t1n"], 0.0)
    out_ = {}
    for k, a in z.items():
        im = sitk.GetImageFromArray(a.astype(np.float32))
        im.CopyInformation(brain)
        out_[k] = im
    return out_


def plain(x):
    """numpy scalars / arrays and nested containers -> plain Python (JSON-safe); NaN stays NaN (json writes NaN)"""
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, np.ndarray):
        return plain(x.tolist()) if x.ndim else plain(x.item())
    if isinstance(x, np.generic):
        return x.item()
    return x


def one(row, params_file):
    from radiomics import featureextractor
    from radiogenomics.regions import REGIONS, region_masks, volumetric_features
    logging.getLogger("radiomics").setLevel(logging.ERROR)
    sitk.ProcessObject.SetGlobalDefaultNumberOfThreads(1)
    t0 = time.time()
    d = load_scan(row)
    seg, sp = arr(d["seg"])
    brain, _ = arr(d["brain"])
    masks = region_masks(seg, brain > 0, RG["ring_mm"], sp)
    vol = volumetric_features(masks, sp)
    imgs = normalise(d["seqs"], d["brain"])
    ext = featureextractor.RadiomicsFeatureExtractor(params_file)
    ext.enableFeatureClassByName("shape", enabled=False)
    shp = featureextractor.RadiomicsFeatureExtractor(params_file)
    shp.disableAllFeatures()
    shp.enableFeatureClassByName("shape")
    rad = {}
    for r in REGIONS:
        m = masks[r]
        n = int(m.sum())
        rad[f"{r}__absent"] = float(n < RG["absent_min_voxels"])
        rad[f"{r}__voxels"] = float(n)
        if n < RG["absent_min_voxels"]:
            continue
        mi = sitk.GetImageFromArray(np.transpose(m.astype(np.uint8), (2, 1, 0)))
        mi.CopyInformation(d["brain"])
        got = {}
        try:
            for k, v in shp.execute(imgs["t1c"], mi).items():
                if not k.startswith("diagnostics"):
                    got[f"{r}__{k.replace('original_', '')}"] = float(v)
            for ch in CHANNELS:
                for k, v in ext.execute(imgs[ch], mi).items():
                    if not k.startswith("diagnostics"):
                        got[f"{r}__{ch}__{k.replace('original_', '')}"] = float(v)
        except ValueError as e:              # PyRadiomics' own mask checks (minimumROIDimensions / minimumROISize)
            rad[f"{r}__absent"] = 1.0
            d["notes"].append(f"region_rejected:{r}:{n} voxels:{e}")
            continue
        rad.update(got)
    return plain(dict(scan_id=row["scan_id"], volumetric=vol, pyradiomics=rad, notes=d["notes"],
                      seconds=time.time() - t0, regions_present=[r for r in REGIONS if rad[f"{r}__absent"] == 0]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cohort", choices=["ALPTDG", "PDGM"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--scans", default="")
    a = ap.parse_args()
    cohort = {"ALPTDG": ALP, "PDGM": PDGM}[a.cohort]
    params = out("configs/pyradiomics_params.yaml")
    params.write_text(yaml.safe_dump(RCFG["pyradiomics"], sort_keys=False))
    out("configs/radiomics_gate0.yaml").write_text(yaml.safe_dump(RCFG, sort_keys=False))
    man = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    man = man[man.cohort == cohort]
    excl_f = out(f"reports/image_check_exclusions_{a.cohort}.txt")
    excl = {l.split("\t")[0] for l in excl_f.read_text().splitlines() if l.strip()} if excl_f.exists() else set()
    rows = [r for r in man.to_dict("records") if r["scan_id"] not in excl]
    if a.scans:
        rows = [r for r in rows if r["scan_id"] in set(a.scans.split(","))]
    rows = rows[: a.limit or None]
    pdir = out(f"features/parts/{a.cohort}")
    pdir.mkdir(parents=True, exist_ok=True)
    todo = [r for r in rows if not (pdir / f"{r['scan_id']}.json").exists()]
    print(f"{cohort}: {len(rows)} scans, {len(rows) - len(todo)} already done, {len(todo)} to extract, {JOBS} workers",
          flush=True)
    failed, t0 = [], time.time()
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    early = None
    ex = ProcessPoolExecutor(JOBS)
    futs = {ex.submit(one, r, str(params)): r["scan_id"] for r in todo}
    try:
        for i, fu in enumerate(as_completed(futs)):
            sid = futs[fu]
            try:
                res = fu.result()
                tmp = pdir / f"{sid}.json.tmp"
                tmp.write_text(json.dumps(res))
                tmp.rename(pdir / f"{sid}.json")       # never a half-written part
            except Exception as e:  # noqa: BLE001
                failed.append((sid, f"{type(e).__name__}: {e}"))
            if i + 1 == min(30, len(todo)) and len(failed) == i + 1:
                early = f"the first {i + 1} scans all failed (e.g. {failed[0][1]}): stopped early"
                print(early, flush=True)
                break
            if (i + 1) % 25 == 0:
                el = time.time() - t0
                print(f"  {i + 1}/{len(todo)}  {el / 60:.1f} min, about {el / (i + 1) * (len(todo) - i - 1) / 60:.0f} "
                      f"min left; failed so far {len(failed)}", flush=True)
    finally:
        ex.shutdown(wait=early is None, cancel_futures=early is not None)
    import radiomics
    secs = [json.loads(p.read_text())["seconds"] for p in pdir.glob("*.json")]
    notes = {}
    rejected = []
    for p in pdir.glob("*.json"):
        for n in json.loads(p.read_text())["notes"]:
            notes[n.split(":")[0]] = notes.get(n.split(":")[0], 0) + 1
            if n.startswith("region_rejected"):
                rejected.append(f"{p.stem} {n}")
    pd.DataFrame(failed, columns=["scan_id", "error"]).to_csv(out(f"reports/extraction_failed_{a.cohort}.csv"), index=False)
    write_md(out(f"reports/05_extraction_{a.cohort}.md"), [
        f"# 5. Feature extraction: {cohort}", "", f"finished {now()}",
        f"- scans in the manifest: {len(man)}; excluded by the image checks: {len(excl)} {sorted(excl)[:10]}",
        f"- extracted (all sessions): {len(secs)}; failed now: {len(failed)} {failed[:5]}",
        f"- wall time this session: {(time.time() - t0) / 60:.1f} min with {JOBS} workers; per scan median "
        f"{np.median(secs) if secs else float('nan'):.0f} s (max {max(secs) if secs else float('nan'):.0f} s)",
        f"- PyRadiomics {radiomics.__version__}; configuration hash {cfg_hash('radiomics_gate0.yaml')}",
        f"- preprocessing notes (number of scans): {notes or 'none'}",
        f"- regions rejected by PyRadiomics' own checks (treated as absent): {len(rejected)} {rejected[:10]}"])
    if early:
        raise SystemExit(early)
    if failed and len(failed) > 0.05 * max(len(todo), 1):
        raise SystemExit(f"{len(failed)} scans failed (> 5%): see reports/extraction_failed_{a.cohort}.csv")


if __name__ == "__main__":
    main()
