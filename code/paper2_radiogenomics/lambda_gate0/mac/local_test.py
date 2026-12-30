"""Part A step 2: local test on the Mac (no Lambda, no true labels in any model).

  ~/venvs/gate0/bin/python ~/paper2_radiogenomics/lambda_gate0/mac/local_test.py [--keep]
Test folder: ~/paper2_gate0_lambda/local_test (FileVault disk). Reads the ALPTDG bundle (~/paper2_gate0_bundle) only.

 1. stand-in PDGM cases (the real PDGM images are only on amel-filesystem): 6 PDGM identifiers rebuilt from ALPTDG
    examinations in the PDGM file layout and label coding (1 NETC, 2 SNFH, 4 ET; no cavity; provider-style brain
    mask), moved by a known rigid or affine transform so that the PDGM registrations are exercised
 2. extraction: the early stop (3 missing examinations -> stops at once), then 3 ALPTDG and 3 PDGM examinations
    extracted and saved (plain JSON numbers, absent regions, cavity absent in PDGM)
 3. duplicate check (--quick): the 2 ALPTDG pairs on the real images (no registration), the PDGM-PDGM pair (rigid) and
    the PDGM-ALPTDG pair (affine) on the stand-ins; reduced calibration
 4. resplit: (a) the result of step 3; (b) a forced rejection of PID0063 / PID0138 -> split v2, leak check
 5. tables + leak check + Gate 0 self-test (separation: fingerprints of every fitted object of an outer fold unchanged
    when that fold is replaced) + Gate 0 on 3 shuffled permutations (G0_QUICK=1: small grids; inner-CV thresholds,
    separation audit, RQ1 pairs, exploratory 1p/19q), on RANDOM feature values for every examination of the manifest
    (label-free), with the real split v2 of step 4b; feasibility CSV (UCSD available vs final) and REPORT 1 on it
 6. Part B guards: --mode true refused without approval / without a lock / with a changed PREREGISTRATION.md; the lock
    written and verified with a frozen copy in a throw-away folder (--verify-lock only: no label is read, nothing
    is fitted)
Writes local_test/REPORT.md. The stand-in images are deleted at the end unless --keep."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import SimpleITK as sitk

KIT = Path(__file__).resolve().parents[1]
PROJECT = KIT.parent
BUNDLE = Path.home() / "paper2_gate0_bundle"
T = Path.home() / "paper2_gate0_lambda/local_test"
PY = sys.executable
ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"
RESULTS = []


def env_for(run, **extra):
    e = dict(os.environ, G0_BASE=str(T / "base"), G0_RUN=str(run), G0_PROJECT=str(PROJECT), G0_JOBS="8",
             PYTHONPATH=str(KIT), OMP_NUM_THREADS="1", PYTHONUNBUFFERED="1")
    e.pop("GATE0_APPROVED", None)
    e.update({k: str(v) for k, v in extra.items()})
    return e


def run(name, args, runpath, expect_ok=True, must_contain=None, **extra):
    t0 = time.time()
    p = subprocess.run([PY, "-m"] + [str(a) for a in args], cwd=KIT, env=env_for(runpath, **extra), capture_output=True, text=True)
    txt = p.stdout + p.stderr
    log = T / "logs" / f"{len(RESULTS):02d}_{name.replace(' ', '_').replace('/', '_')}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(txt)
    ok = (p.returncode == 0) == expect_ok and (must_contain is None or must_contain in txt)
    RESULTS.append(dict(step=name, ok=ok, exit=p.returncode, minutes=round((time.time() - t0) / 60, 1), log=log.name))
    print(f"[{'OK ' if ok else 'BAD'}] {name} (exit {p.returncode}, {RESULTS[-1]['minutes']} min)", flush=True)
    if not ok:
        print("\n".join(txt.splitlines()[-25:]))
    return ok, txt


def check(name, cond, detail=""):
    RESULTS.append(dict(step=name, ok=bool(cond), exit="", minutes="", log=detail))
    print(f"[{'OK ' if cond else 'BAD'}] {name} {detail}", flush=True)
    return bool(cond)


# ------------------------------------------------------------------------------------------------ 1. stand-in PDGM
def standin(src_row, key, kind, angle_deg, shift_mm, scale=1.0):
    D = T / "base/data" / PDGM / f"{key}_nifti"
    D.mkdir(parents=True, exist_ok=True)
    src = BUNDLE / "data"
    rd = lambda c, px=sitk.sitkFloat32: sitk.DICOMOrient(sitk.ReadImage(str(src / src_row[c]), px), "LPS")  # noqa: E731
    ref = rd("t1c")
    c = ref.TransformContinuousIndexToPhysicalPoint([(n - 1) / 2 for n in ref.GetSize()])
    if kind == "rigid":
        tr = sitk.Euler3DTransform(c, 0, 0, np.deg2rad(angle_deg), (shift_mm, -shift_mm, 0))
    else:
        tr = sitk.AffineTransform(3)
        tr.SetCenter(c)
        a = np.deg2rad(angle_deg)
        R = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]]) * scale
        tr.SetMatrix(R.ravel().tolist())
        tr.SetTranslation((shift_mm, shift_mm, -shift_mm))
    for c_, suf in (("t1n", "T1"), ("t1c", "T1c"), ("t2w", "T2"), ("t2f", "FLAIR")):
        im = sitk.Resample(rd(c_), ref, tr, sitk.sitkLinear, 0.0, sitk.sitkFloat32)
        sitk.WriteImage(im, str(D / f"{key}_{suf}.nii.gz"))
    seg = sitk.GetArrayFromImage(sitk.Resample(rd("expert_mask"), ref, tr, sitk.sitkNearestNeighbor, 0.0))
    seg = np.rint(seg).astype(np.uint8)
    pd_seg = np.zeros_like(seg)
    pd_seg[seg == 1], pd_seg[seg == 2], pd_seg[seg == 3] = 1, 2, 4          # PDGM coding; cavity (4) dropped
    s = sitk.GetImageFromArray(pd_seg)
    s.CopyInformation(ref)
    sitk.WriteImage(s, str(D / f"{key}_tumor_segmentation.nii.gz"))
    t1c = sitk.ReadImage(str(D / f"{key}_T1c.nii.gz"))
    b = sitk.BinaryFillhole(sitk.Cast(t1c != 0, sitk.sitkUInt8))
    sitk.WriteImage(b, str(D / f"{key}_brain_segmentation.nii.gz"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    keep = ap.parse_args().keep
    if T.exists():
        shutil.rmtree(T)
    (T / "base/data").mkdir(parents=True)
    os.symlink(BUNDLE / "data" / ALP, T / "base/data" / ALP)
    os.symlink(BUNDLE / "inputs", T / "base/inputs")
    FROZEN = BUNDLE / "inputs/datacheck/frozen/work"
    man = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    links = pd.read_csv(FROZEN / "patient_links.csv", dtype=str)
    sus = pd.read_csv(FROZEN / "suspected_links.csv", dtype=str)
    involved = set(links.alptdg_key) | {k.split(":")[1] for k in pd.concat([sus.key_a, sus.key_b]) if k.startswith(ALP)}
    free = sorted(set(man[man.cohort == ALP].patient_key) - involved)
    a_rows = {r.scan_id: r._asdict() for r in man[man.cohort == ALP].itertuples()}
    row = lambda k, t: a_rows[f"{ALP}__{k}_time{t}"]  # noqa: E731
    print("== 1. stand-in PDGM cases", flush=True)
    plan = [("PID1506", row(free[0], 1), "rigid", 4, 3), ("PID1552", row(free[0], 2), "rigid", -3, -2),
            ("PID1808", row("PID0038", 1), "affine", 3, 2), ("PID1507", row("PID0174", 1), "affine", -2, 3),
            ("PID1494", row(free[1], 1), "rigid", 2, 1), ("PID1495", row(free[2], 1), "rigid", -2, 2)]
    for key, r, kind, ang, sh in plan:
        standin(r, key, kind, ang, sh, scale=1.04 if kind == "affine" else 1.0)
    check("stand-in PDGM cases written (6 identifiers, PDGM layout and coding)",
          len(list((T / "base/data" / PDGM).glob("*_nifti/*_T1c.nii.gz"))) == 6,
          f"from ALPTDG {free[0]} (t1, t2), PID0038, PID0174, {free[1]}, {free[2]}")

    # ------------------------------------------------------------------------------------ 2. extraction
    print("== 2. extraction", flush=True)
    neg = T / "run_neg"
    have_files = {k for k, *_ in plan}
    missing = [s for s in man[man.cohort == PDGM].scan_id if s.split("__")[1] not in have_files][:3]
    run("extraction stops at once when the first examinations all fail (3 PDGM examinations without files)",
        ["g0.extract", "PDGM", "--scans", ",".join(missing)],
        neg, expect_ok=False, must_contain="stopped early")
    R1 = T / "run1"
    a_scans = [f"{ALP}__PID0063_time1", f"{ALP}__PID0138_time1", f"{ALP}__PID0098_time2"]
    p_scans = [f"{PDGM}__PID1506", f"{PDGM}__PID1808", f"{PDGM}__PID1494"]
    run("extract 3 ALPTDG examinations", ["g0.extract", "ALPTDG", "--scans", ",".join(a_scans)], R1)
    run("extract 3 PDGM examinations (stand-ins)", ["g0.extract", "PDGM", "--scans", ",".join(p_scans)], R1)
    parts = {s: R1 / "outputs/features/parts" / ("ALPTDG" if s.startswith(ALP) else "PDGM") / f"{s}.json"
             for s in a_scans + p_scans}
    ok_saved = all(p.exists() for p in parts.values())
    check("all 6 examinations saved as JSON parts", ok_saved)
    if ok_saved:
        J = {s: json.loads(p.read_text()) for s, p in parts.items()}
        nfeat = {s: sum(1 for k in j["pyradiomics"] if "__" in k) for s, j in J.items()}
        check("every saved value is a plain number", all(isinstance(v, (int, float)) for j in J.values()
                                                          for v in list(j["pyradiomics"].values()) + list(j["volumetric"].values())),
              f"features per examination {sorted(set(nfeat.values()))}")
        check("PDGM stand-ins: cavity absent (RC__absent = 1), lesion regions present",
              all(J[s]["pyradiomics"]["RC__absent"] == 1 and J[s]["pyradiomics"]["whole__absent"] == 0 for s in p_scans))
        check("ALPTDG: whole lesion present", all(J[s]["pyradiomics"]["whole__absent"] == 0 for s in a_scans),
              f"regions present {[J[s]['regions_present'] for s in a_scans]}")
        sec = [J[s]["seconds"] for s in J]
        check("seconds per examination (1 worker each)", True, f"{min(sec):.0f}-{max(sec):.0f} s")

    # ------------------------------------------------------------------------------------ 3. duplicate check
    print("== 3. duplicate check (quick)", flush=True)
    ok, _ = run("duplicate check --quick", ["g0.dup_check", "--quick"], R1)
    if ok:
        P = pd.read_csv(R1 / "outputs/duplicates/pairs.csv")
        aa = P[P.type == "AA"]
        check("ALPTDG pairs PID0063/PID0138 and PID0098/PID0099 compared", len(aa) == 2 and aa.ok.fillna(False).all(),
              "; ".join(f"{r.key_a.split(':')[1]}~{r.key_b.split(':')[1]} S={r.S:.3f} {r.decision}" for r in aa.itertuples()))
        pp = P[(P.key_a == f"{PDGM}:PID1506") & (P.key_b == f"{PDGM}:PID1552")]
        check("PDGM-PDGM pair (rigid registration) on stand-ins of one patient: high S",
              len(pp) == 1 and pp.S.iloc[0] > 0.5, f"S={pp.S.iloc[0]:.3f} {pp.decision.iloc[0]}" if len(pp) else "")
        pa = P[(P.key_a == f"{ALP}:PID0038") & (P.key_b == f"{PDGM}:PID1808")]
        check("PDGM-ALPTDG pair (affine registration) on a stand-in of the same examination: high S",
              len(pa) == 1 and pa.S.iloc[0] > 0.8, f"S={pa.S.iloc[0]:.3f} {pa.decision.iloc[0]}" if len(pa) else "")
        C = pd.read_csv(R1 / "outputs/duplicates/calibration.csv")
        cs = C.groupby(["type", "set"]).S.agg(["count", "median"]).round(3)
        check("calibration pairs of every type computed", set(C.type) >= {"AA", "PP", "PA"}, cs.to_dict("index").__str__())
        s = json.loads((R1 / "outputs/duplicates/summary.json").read_text())
        check("11 PDGM groups and 2 ALPTDG pairs recognised", s["pdgm_groups"] == 11 and s["alptdg_pairs"] == 2, str(s))
        check("visual check images written", len(list((R1 / "outputs/duplicates/png").glob("*.png"))) >= 4)

    # ------------------------------------------------------------------------------------ 4. resplit + leak check
    print("== 4. resplit and leak check", flush=True)
    run("resplit after the quick duplicate check", ["g0.resplit"], R1)
    run("leak check of the split", ["g0.leakcheck", "split"], R1)
    RF = T / "run_forced"
    (RF / "outputs/duplicates").mkdir(parents=True)
    pd.DataFrame([dict(key_a=f"{ALP}:PID0063", key_b=f"{ALP}:PID0138")]).to_csv(
        RF / "outputs/duplicates/rejected_links.csv", index=False)
    ok, txt = run("resplit with a forced rejection of PID0063 / PID0138", ["g0.resplit"], RF, must_contain="Split v2 SHA-256")
    ok2, txt2 = run("leak check of split v2", ["g0.leakcheck", "split"], RF, must_contain="LEAK CHECK PASSED")
    v2 = RF / "outputs/split/v2"
    if (v2 / "patients.csv").exists():
        p2 = pd.read_csv(v2 / "patients.csv")
        m2 = pd.read_csv(v2 / "manifest.csv", dtype={"patient_key": str})
        pa_, pb_ = (m2[(m2.cohort == ALP) & (m2.patient_key == k)].patient_id.iloc[0] for k in ("PID0063", "PID0138"))
        sp = dict(zip(p2.patient_id, p2.split))
        check("PID0063 and PID0138 became two patients in the same partition (minimal change)",
              pa_ != pb_ and sp.get(pa_) == sp.get(pb_), f"{pa_} {sp.get(pa_)} / {pb_} {sp.get(pb_)}")

    # ------------------------------------------------------------------------------------ 5. tables + Gate 0
    print("== 5. tables and Gate 0 on random features, shuffled labels", flush=True)
    RS = T / "run_synth"
    (RS / "outputs/split").mkdir(parents=True)
    shutil.copy(RF / "outputs/split/CURRENT", RS / "outputs/split/CURRENT")
    ta = max((J[s_] for s_ in a_scans), key=lambda j: len(j["pyradiomics"])) if ok_saved else None
    if ta is None:
        check("synthetic features need one real extracted part", False)
    else:
        rng = np.random.default_rng(12345)
        m2 = pd.read_csv(v2 / "manifest.csv", dtype={"patient_key": str})
        keys = [k for k in ta["pyradiomics"] if "__" in k]
        vkeys = list(ta["volumetric"])
        for r in m2.itertuples():
            tag = "ALPTDG" if r.cohort == ALP else "PDGM"
            d = RS / "outputs/features/parts" / tag
            d.mkdir(parents=True, exist_ok=True)
            rad = {k: float(rng.normal()) for k in keys}
            for reg in ("ET", "NETC", "SNFH", "RC", "ring", "whole"):
                if f"{reg}__absent" in rad:
                    rad[f"{reg}__absent"] = 0.0
            if tag == "PDGM":
                rad = {k: v for k, v in rad.items() if not k.startswith("RC__")}
                rad.update({"RC__absent": 1.0, "RC__voxels": 0.0})
            elif rng.random() < 0.3:                                    # some examinations without ET
                rad = {k: v for k, v in rad.items() if not k.startswith("ET__")}
                rad.update({"ET__absent": 1.0, "ET__voxels": 0.0})
            vol = {k: float(abs(rng.normal())) for k in vkeys}
            (d / f"{r.scan_id}.json").write_text(json.dumps(dict(scan_id=r.scan_id, pyradiomics=rad, volumetric=vol,
                                                                 notes=[], seconds=0.0, regions_present=[])))
        check("random (label-free) feature parts for every examination of the manifest", True,
              f"{len(m2)} examinations x {len(keys)} PyRadiomics columns")
        run("leak check of split v2 (frozen for the Gate 0 test)", ["g0.leakcheck", "split"], RS)
        run("tables", ["g0.tables"], RS)
        run("leak check of the Gate 0 input tables", ["g0.leakcheck", "tables"], RS, must_contain="**OK**")
        run("Gate 0 self-test (quick grids)", ["g0.gate0", "--selftest"], RS, must_contain="ALL CHECKS PASSED", G0_QUICK=1)
        ok, txt = run("Gate 0 on 3 shuffled permutations (quick grids)", ["g0.gate0", "--mode", "shuffled"], RS,
                      must_contain="every AUROC near 0.5", G0_QUICK=1)
        rep = RS / "outputs/gate0_shuffled/perm_1/report.md"
        if rep.exists():
            r = rep.read_text()
            check("shuffled report has the AUROC table, thresholds, RQ1, pairs, encoder-eligible, sensitivity, hashes",
                  all(h in r for h in ("## All AUROCs", "## Thresholds", "## RQ1: PDGM", "development pre/post pairs",
                                       "Encoder-eligible", "## Sensitivity", "## Hashes")))
            pr = pd.read_csv(RS / "outputs/gate0_shuffled/perm_1/pairs_development.csv")
            check("development pairs scored on both examinations by both classifiers", len(pr) > 0 and
                  pr[["p_post_alptdg_model", "p_pre_alptdg_model", "p_pre_pdgm_model", "p_post_pdgm_model"]].notna().all().all(),
                  f"{len(pr)} development pairs")
            fits = pd.read_csv(RS / "outputs/gate0_shuffled/perm_1/fits.csv")
            check("nested pipeline: classifier chosen inside each training fold", "classifier" in fits and
                  fits[fits.model.str.endswith("nested")].classifier.notna().all(),
                  str(fits[fits.model.str.endswith("nested")].classifier.value_counts().to_dict()))
            ee = pd.read_csv(RS / "outputs/gate0_shuffled/perm_1/oof_encoder_eligible.csv")
            check("encoder-eligible development patients: out-of-fold predictions written", len(ee) > 0, f"{len(ee)} patients")
            au = pd.read_csv(RS / "outputs/gate0_shuffled/perm_1/separation_audit.csv")
            check("separation audit: every fit (outer and inner threshold fits) excluded its outer fold",
                  len(au) > 0 and (au.fit_patients_in_outer_fold == 0).all() and (au.kind == "inner").any(),
                  f"{len(au)} fits, {int((au.kind == 'inner').sum())} inner threshold fits")
            th = pd.read_csv(RS / "outputs/gate0_shuffled/perm_1/thresholds.csv")
            check("thresholds per outer fold from the inner cross-validation (age only and primary, both cohorts)",
                  len(th) == 4 and th.filter(like="threshold_fold").notna().all().all())
            check("exploratory 1p/19q section and table written", "1p/19q codeletion" in r and
                  (RS / "outputs/gate0_shuffled/perm_1/codel_exploratory.csv").exists())
        st = RS / "outputs/gate0_selftest/checks.json"
        if st.exists():
            cj = json.loads(st.read_text())
            check("self-test: fingerprints of all fitted objects of the outer fold unchanged when it is replaced",
                  any(k.startswith("fingerprints") and v is True for k, v in cj.items()))
        # feasibility CSV and REPORT 1 on the test split
        shutil.copytree(R1 / "outputs/duplicates", RS / "outputs/duplicates", dirs_exist_ok=True)
        FE = T / "feasibility_v2"
        p = subprocess.run([PY, str(KIT / "mac/feasibility_v6.py"), "--split", str(v2), "--out", str(FE)],
                           capture_output=True, text=True)
        (T / "logs" / "feasibility.log").write_text(p.stdout + p.stderr)
        if check("feasibility CSV on split v2 (protocol v6 data rules)", p.returncode == 0):
            fv = pd.read_csv(FE / "appendix_b_A1_A10_v6.csv", dtype=str).set_index("row")
            check("UCSD-PTGBM available and final population as separate rows",
                  {"A10_available", "A10"} <= set(fv.index),
                  f"available {fv.loc['A10_available', 'unique_patients']}, final {fv.loc['A10', 'unique_patients']}")
            p = subprocess.run([PY, str(KIT / "mac/report1.py"), "--run", str(RS), "--split", str(v2), "--feas", str(FE),
                                "--out", str(T / "REPORT_1_test.md")], capture_output=True, text=True)
            (T / "logs" / "report1.log").write_text(p.stdout + p.stderr)
            check("REPORT 1 written (duplicates, split hash, leak check, counts per partition, UCSD rows)",
                  p.returncode == 0 and "UCSD-PTGBM final analysis population" in (T / "REPORT_1_test.md").read_text(),
                  str(T / "REPORT_1_test.md"))

        # -------------------------------------------------------------------------------- 6. Part B guards
        print("== 6. Part B guards (no true-label run)", flush=True)
        run("--mode true refused without GATE0_APPROVED", ["g0.gate0", "--mode", "true"], RS, expect_ok=False,
            must_contain="refused")
        run("--mode true refused without a lock file", ["g0.gate0", "--mode", "true"], RS, expect_ok=False,
            must_contain="no lock file", GATE0_APPROVED="yes", G0_LOCK=T / "nolock.json")
        proj = T / "proj"
        shutil.copytree(PROJECT / "src", proj / "src", ignore=shutil.ignore_patterns("__pycache__"))
        sha = json.loads((RS / "outputs/split/FINAL.json").read_text())["splits_json_sha256"]
        (proj / "PREREGISTRATION.md").write_text(f"Date fixed: 2026-11-29 (local test)\nsplit SHA-256 {sha}\n")
        fz = proj / "preregistration_frozen"
        fz.mkdir()
        copy = fz / "PREREGISTRATION_test.md"                     # no git: frozen, dated, read-only copy
        shutil.copy(proj / "PREREGISTRATION.md", copy)
        os.chmod(copy, 0o444)
        lk = dict(G0_PROJECT=proj, G0_PREREG=proj / "PREREGISTRATION.md", G0_LOCK=RS / "gate0_lock.json")
        run("lock written (frozen copy, PREREGISTRATION.md, code, split, tables)",
            ["g0.lock", "--frozen", copy, "--frozen-at", "2026-11-29 00:00 (test)", "--tables", RS / "outputs/tables",
             "--split", v2], RS, **lk)
        run("--verify-lock passes when everything matches (no label read)", ["g0.gate0", "--verify-lock"], RS,
            must_contain="lock OK", GATE0_APPROVED="yes", **lk)
        with open(proj / "PREREGISTRATION.md", "a") as f:
            f.write("changed after the freeze\n")
        run("--mode true refused when PREREGISTRATION.md changed after the freeze", ["g0.gate0", "--mode", "true"], RS,
            expect_ok=False, must_contain="differs from its frozen copy", GATE0_APPROVED="yes", **lk)
        run("Part A verdict module runs (expected FAILED here: quick test, no Lambda stages)", ["g0.parta_checks"], RS,
            expect_ok=False, must_contain="PART A (Lambda) FAILED")

    # ------------------------------------------------------------------------------------ report
    if not keep:
        shutil.rmtree(T / "base/data" / PDGM, ignore_errors=True)
        for d in ("run1", "run_neg"):
            shutil.rmtree(T / d / "outputs/features/parts", ignore_errors=True)
        shutil.rmtree(RS / "outputs/features/parts", ignore_errors=True)
    R = pd.DataFrame(RESULTS)
    n_bad = int((~R.ok).sum())
    lines = ["# Local test on the Mac (Part A step 2)", "", time.strftime("%Y-%m-%d %H:%M"), "",
             "No Lambda, no true labels in any model: Gate 0 ran on random feature values with permuted labels; the "
             "PDGM cases are stand-ins built from ALPTDG examinations (the real PDGM images are on amel-filesystem only).",
             "", "| step | result | exit | min | detail / log |", "|---|---|---|---|---|"] + \
            [f"| {r.step} | {'OK' if r.ok else '**FAILED**'} | {r.exit} | {r.minutes} | {r.log} |" for r in R.itertuples()] + \
            ["", f"**{'ALL STEPS OK' if n_bad == 0 else f'{n_bad} STEP(S) FAILED'}** (logs: {T / 'logs'})"]
    (T / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[-1:]))
    print(f"report: {T / 'REPORT.md'}")
    sys.exit(0 if n_bad == 0 else 1)


if __name__ == "__main__":
    main()
