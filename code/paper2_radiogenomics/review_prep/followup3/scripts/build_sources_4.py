"""SOURCES_4.csv for REVIEW_PREP_4.md: every source file with its SHA-256, and every quoted line checked against the
file (the expected text must be on that line; stops otherwise). Read-only.
  ~/venvs/gate0/bin/python -I -B build_sources_4.py <out_dir>
"""
import csv
import hashlib
import sys
from pathlib import Path

H = Path.home()
R = H / "paper2_radiogenomics"
FIN = H / "paper2_final_results/FINAL_final_20261218_2210_rerun1"
PA = H / "paper2_final_results/L2/final_20261218_2210/shared/PHASE_A"
AB = H / "paper2_ablation_results/ANALYSIS"
FILES = {
    "S1": FIN / "REPORT_FINAL.md",
    "S2": FIN / "predictions_all_conditions.csv",
    "S3": PA / "deep_predictions.csv",
    "S4": PA / "conditions.csv",
    "S4b": PA / "radiomics_conditions.csv",
    "S5": H / "paper2_stage6_results/FINAL/final_models/radiomics+age__nested.joblib",
    "S6": H / "paper2_stage6_results/FINAL/final_models/refit_info.json",
    "S7": R / "lambda_stage6/mac/stage6_mac.py",
    "S8": R / "lambda_final/mac/phase_b.py",
    "S9": R / "preregistration_frozen/PREREGISTRATION_stage6_20261202_124541.md",
    "S10": H / "paper2_final_prelaunch/OPERATIONAL_SPECIFICATIONS_2026-12-10.md",
    "S11": R / "DECISIONS_LOG.md",
    "S12": R / "paper_update_20261228/source_24dec_original/main.tex",
    "S13": R / "review_prep/REVIEW_PREP.md",
    "S14": R / "lambda_gate0/configs/radiomics_gate0.yaml",
    "S15": R / "lambda_gate0/g0/extract.py",
    "S16": R / "lambda_final/configs/final.yaml",
    "S17": R / "lambda_gate0/g0/imaging.py",
    "S18": H / "paper2_datacheck/appendix_b/appendix_b.py",
    "S18b": H / "paper2_datacheck/out/appendixB_final_gate0v6_20261129_1213/ucsd_patients_appendix_b.csv",
    "S19": R / "lambda_final/mac/prepare_final_bundle.py",
    "S20a": AB / "stability_seed_mean.csv",
    "S20b": AB / "stability_per_seed.csv",
    "S20c": AB / "stability_per_fit.csv",
    "S21": R / "review_prep/followup/imaging_only_stability.csv",
    "S22": H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/gate0_TRUE/oof_UCSF-ALPTDG.parquet",
    "S23": H / "paper2_stage6_results/FINAL/REPORT_STAGE6_DEV.md",
    "S24": H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json",
    "S25": R / "lambda_gate0/g0/models.py",
    "S26": R / "lambda_final/mac/phaseb_lib.py",
    "S27": R / "preregistration_frozen/PREREGISTRATION_20261130_001154.md",
}
# (source, line, text that must be on the line, what it supports)
LINES = [
    ("S1", 19, "| arm A | 46 (24 / 22) | 0.858 (0.742 to 0.951)", "P6 arm A held-out AUROC"),
    ("S1", 20, "| radiomics + age (nested) | 46 (24 / 22) | 0.915 (0.820 to 0.985)", "P4.1 radiomics held-out 0.915"),
    ("S1", 27, "Multi-task model (secondary comparator, AUROC only; not in the Holm family): 0.917 (0.830 to 0.977)", "P6"),
    ("S1", 44, "| multi-task minus arm A | 0.059 (0.006 to 0.123) | 0.0496 |", "P6"),
    ("S1", 192, "| arm A | 27 (13) |", "P3 held-out arm A"),
    ("S1", 192, "| 0.036 (0.015 to 0.060) | 1 | 1 | 0 |", "P3 held-out arm A"),
    ("S1", 193, "| 0.042 (0.021 to 0.066) | 0 | 0 | 0 |", "P3 held-out radiomics"),
    ("S1", 202, "| 0.006 (-0.021 to 0.035) |", "P3 held-out difference"),
    ("S1", 305, "| arm A | 112 (10) | 0.798 (0.614 to 0.931)", "P3, P4.1"),
    ("S1", 305, "| 0.028 (0.018 to 0.039) | 2 | 1 | 1 |", "P3 UCSD arm A"),
    ("S1", 306, "| 112 (10) | 0.727 (0.547 to 0.893)", "P4.1"),
    ("S1", 306, "| 0.117 (0.088 to 0.146) | 19 | 12 | 7 |", "P3 UCSD radiomics"),
    ("S1", 315, "| 0.089 (0.060 to 0.118) |", "P3 UCSD difference"),
    ("S1", 325, "| radiomics + age (nested) | 122 (12) | 0.602 (0.395 to 0.798)", "P4.1"),
    ("S1", 418, "| arm A | 139 (23) |", "P3 pooled arm A"),
    ("S1", 418, "| 0.029 (0.021 to 0.039) | 3 | 2 | 1 |", "P3 pooled arm A"),
    ("S1", 419, "| 0.102 (0.080 to 0.127) | 19 | 12 | 7 |", "P3 pooled radiomics"),
    ("S1", 428, "| 0.073 (0.050 to 0.096) |", "P3 pooled difference"),
    ("S1", 575, "| arm A | 122 (12 / 110) | 0.829 (0.684 to 0.945)", "P4.1"),
    ("S1", 576, "| radiomics + age (nested) | 122 (12 / 110) | 0.602 (0.395 to 0.798)", "P4.1"),
    ("S1", 578, "| age only | 122 (12 / 110) | 0.822 (0.674 to 0.937)", "P4.1, P4.3"),
    ("S7", 5, "refit    radiomics+age__nested, volumetric+age__logreg, age_only refitted on all 189", "P1.5"),
    ("S7", 79, "gs = _search(sp[\"learner\"], X, y,", "P1.5"),
    ("S7", 83, "joblib.dump(est, f)", "P1.5"),
    ("S8", 108, "def frozen_model(m):", "P1.5"),
    ("S8", 110, "return joblib.load(FINAL6 / f\"{m}.joblib\")", "P1.5"),
    ("S8", 137, "frozen radiomics + age and volumes + age (and age only) on every condition", "P1.5"),
    ("S9", 377, "1. Final models. Arm A (the proposed model of Gate 1) and arm C: cross-validation ensemble = mean P(IDH-mutant) of", "P1.5"),
    ("S9", 380, "refitted once on all 189 development patients (first post-treatment examination) with the Gate 0 code, selection", "P1.5"),
    ("S10", 87, "Stage 6 A1: \"refitted once on all 189 development patients", "P1.5"),
    ("S11", 491, "d1a42281c40c502bdc0c565cc4df64de976b425afe3701415f38f31d0e4dcd64", "P1.5 joblib hash recorded 10 Dec"),
    ("S11", 471, "## 2026-12-10 11:50 CET", "P1.5, P5.2"),
    ("S11", 1280, "## 2026-12-18 19:30 CET: two unintended displays", "P5.1"),
    ("S11", 1284, "Held-out label row (before 11:12 CET)", "P5.1"),
    ("S11", 1288, "Held-out patient, Paper 1 segmentation row (about 12:00 CET)", "P5.1"),
    ("S11", 1293, "Both were shown on screen in the session only: not saved, copied, used in any analysis or passed on.", "P5.1"),
    ("S11", 1294, "No frozen code, model, threshold, input or result was changed", "P5.1"),
    ("S11", 1298, "Prevention: Gate 0 split tables are read only through named ID columns (pandas usecols), never previewed.", "P5.1"),
    ("S11", 149, "## 2026-12-02 12:46 CET: stage 6 (development part) corrected and re-frozen before any run", "P5.2, P6"),
    ("S11", 245, "## 2026-12-04 09:34 CET: amendment to protocol v6 approved and frozen", "P5.2"),
    ("S11", 459, "## 2026-12-07 10:06 CET: addendum of 6-7 December 2026 confirmed and frozen", "P5.2"),
    ("S11", 503, "## 2026-12-10 13:10 CET: operational specifications fixed", "P5.2"),
    ("S11", 686, "## 2026-12-11 07:15 CET: supplement to the operational specifications", "P5.2"),
    ("S11", 863, "## 2026-12-11 13:05 CET: implementation addendum approved and frozen", "P5.2"),
    ("S11", 884, "## 2026-12-11 14:20 CET: final-evaluation code frozen", "P5.2"),
    ("S11", 907, "## 2026-12-11 19:00 CET: L1 (UCSD-PTGBM download), format stop, L1R re-orientation and final lock", "P5.2"),
    ("S11", 1166, "## 2026-12-18 19:30 CET: L2 run 2 (final_20261218_1848) stopped at A0 step 4", "P5.3"),
    ("S11", 1300, "## 2026-12-18 20:00 CET: A0 quarantine done", "P5.3"),
    ("S11", 1353, "## 2026-12-18 22:07 CET: final-evaluation code frozen", "P5.3"),
    ("S11", 1366, "## 2026-12-18 22:15 CET: L2 run 3 (final_20261218_2003) stopped at A0 step 5", "P5.3"),
    ("S11", 1475, "## 2026-12-18 22:45 CET: L2 run 4 (final_20261218_2210) started", "P5.3"),
    ("S11", 1495, "## 2026-12-19 01:20 CET: A4 record", "P5.3"),
    ("S11", 1534, "## 2026-12-19 03:35 CET: Phase B of run final_20261218_2210 stopped on a voxel count written \"13.0\"", "P5.4"),
    ("S11", 1536, "Phase B was started by the investigator at 01:27:59 CET", "P5.3, P5.4"),
    ("S11", 1674, "## 2026-12-19 10:05 CET: Phase B re-run of run final_20261218_2210 completed", "P5.4"),
    ("S12", 120, "An inner three-fold cross-validation within each training fold selected the classifier, features, and hyperparameters.", "P1.5"),
    ("S12", 126, "each held-out or external patient was predicted using the mean of all 15 models", "P1.5"),
    ("S12", 149, "and each result was computed once, after a one-time marker had been written", "P5.5"),
    ("S13", 395, "## B8. History of the primary comparator", "P6"),
    ("S14", 7, "resample_mm: [1.0, 1.0, 1.0]", "P4.3"),
    ("S14", 9, "Intensity normalisation = the PyRadiomics formula (x - mean) / sd * normalizeScale", "P4.3"),
    ("S14", 13, "normalisation: brain_zscore", "P4.3"),
    ("S14", 19, "UCSF-ALPTDG: nonzero", "P4.3"),
    ("S14", 35, "binWidth: 5", "P4.3"),
    ("S14", 47, "voxelArrayShift: 300", "P4.3"),
    ("S15", 32, "def normalise(seqs, brain):", "P4.3"),
    ("S15", 39, "a = (a - v.mean()) / (v.std() + 1e-6)", "P4.3"),
    ("S15", 44, "z = {k: v * PP[\"normalize_scale\"] for k, v in z.items()}", "P4.3"),
    ("S16", 35, "cohort_settings: UCSF-ALPTDG", "P4.3"),
    ("S18", 13, "Exposure (patient level, conservative)", "P4.1"),
    ("S18", 15, "segmentation-eligible = >= 1 fold model never saw the patient", "P4.1"),
    ("S19", 117, "eligible_source=src(r.folds_seen) if bool(r.seg_eligible) else \"\"", "P4.1"),
    ("S23", 36, "radiomics refits vs Gate 0 out-of-fold max |diff| 0.000000", "P1.2"),
    ("S25", 54, "(\"impute\", SimpleImputer(strategy=\"median\", add_indicator=True)), (\"var\", VarianceThreshold(1e-8)),", "P4.2"),
    ("S25", 62, "LogisticRegression(penalty=\"l1\", solver=\"saga\", max_iter=20000, class_weight=\"balanced\"", "P4.2"),
    ("S25", 78, "\"l1_logreg\": {\"C\": [0.01, 0.05, 0.1, 0.5, 1]},", "P4.2"),
    ("S25", 71, "return TabPFNClassifier(device=device, random_state=seed)", "P1.2"),
    ("S26", 189, "ek = \"expert_indep_pass\" if src == \"indep\"", "pairing rule"),
]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(out):
    out = Path(out)
    hs = {k: sha(p) for k, p in FILES.items()}
    rows = [dict(id=k, path=str(p).replace(str(H), "~"), line="", check_text="", supports="file", sha256=hs[k])
            for k, p in FILES.items()]
    bad = []
    cache = {}
    for k, n, txt, what in LINES:
        if k not in cache:
            cache[k] = FILES[k].read_text(errors="replace").splitlines()
        line = cache[k][n - 1] if n <= len(cache[k]) else ""
        if txt not in line.replace("\u2019", "'"):
            bad.append((k, n, txt))
        rows.append(dict(id=k, path=str(FILES[k]).replace(str(H), "~"), line=n, check_text=txt, supports=what, sha256=hs[k]))
    if bad:
        sys.exit("STOP, quoted text not on the stated line: " + repr(bad))
    with open(out / "SOURCES_4.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"SOURCES_4.csv: {len(FILES)} files, {len(LINES)} quoted lines, all found on their stated line")
    for k in ("S1", "S2", "S3", "S5", "S8", "S9", "S10", "S12"):
        print(k, hs[k][:16])


if __name__ == "__main__":
    main(sys.argv[1])
