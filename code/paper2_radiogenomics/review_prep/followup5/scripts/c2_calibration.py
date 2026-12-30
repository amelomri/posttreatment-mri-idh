"""POST HOC, read-only (follow-up 5, 30 Dec 2026). C2: how the UCSD-PTGBM calibration intercept and slope of
REPORT_FINAL.md section 14 were computed. Frozen predictions only; no model, no fitting of any prediction model.

Reproduction first (stops on any difference):
  R0 SHA-256 of phaseb_lib.py, phase_b.py, predictions_all_conditions.csv, REPORT_FINAL.md, calibration_ucsd.csv;
  R1 the frozen phaseb_lib.calibration on the frozen UCSD expert-mask predictions and labels (122 patients, 12
     IDH-mutant; patient set as phase_b.external_block) gives the values of calibration_ucsd.csv (every model,
     |difference| <= 1e-12, as follow-up 3) and exactly the REPORT_FINAL.md section 14 lines.
For information only: the intercept of the joint fit (intercept and slope in one model, the fit whose slope is
reported) for radiomics + age and arm A; the Brier score of a constant prediction 12/122; probabilities clipped.
  ~/venvs/gate0/bin/python -I -B c2_calibration.py <out_dir>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common5 as C  # noqa: E402

Q3, PL, RAD = C.Q3, C.PL, C.RAD
CAL = Q3.REPF.parent / "calibration_ucsd.csv"
LABEL = {"armA": "arm A", RAD: "radiomics + age (nested)", "volumetric+age__logreg": "volumes + age",
         "age_only": "age only", "armC": "arm C", "robust": "robust", "imaging_only": "imaging-only"}


def main(out):
    out = Path(out)
    checks = {}
    C.check_frozen()
    C.src(CAL, "016351395ffcaa8d0f79e693cb1d96d35223558d284a4bf29ce6ad662bfe080d")
    checks["R0_inputs_sha256"] = "all match"
    y, U = C.labels()
    P = pd.read_csv(Q3.PRED)
    X = P[(P.set == "ucsd") & (P.condition == "expert") & P.patient_id.isin(U)]
    W = X.pivot_table(index="patient_id", columns="model", values="p")
    pid = sorted(W.index)
    yy = np.array([y[p] for p in pid])
    if (len(pid), int(yy.sum())) != (122, 12):
        C.stop(f"UCSD set {len(pid)} / {int(yy.sum())}")
    ref = pd.read_csv(CAL, float_precision="round_trip").set_index("model")
    rep = Q3.REPF.read_text().splitlines()
    rows, info, maxd = [], {}, 0.0
    for m in ref.index:
        p = W.loc[pid, m].to_numpy()
        c, _ = PL.calibration(yy, p)
        for k in ("intercept", "slope", "brier"):
            d = abs(c[k] - ref.loc[m, k])
            maxd = max(maxd, d)
            if d > 1e-12:     # same tolerance as follow-up 3 (floating-point noise of the IRLS solve only)
                C.stop(f"R1 {m} {k}: {c[k]!r} vs calibration_ucsd.csv {ref.loc[m, k]!r}")
        line = f"| {LABEL[m]} | {PL.f3(c['intercept'])} | {PL.f3(c['slope'])} | {PL.f3(c['brier'])} |"
        if line not in rep:
            C.stop(f"R1 REPORT_FINAL line not found: {line}")
        pc = np.clip(p, 1e-6, 1 - 1e-6)
        lp = np.log(pc / (1 - pc))
        one = np.ones((len(yy), 1))
        joint = PL._logit_fit(yy.astype(float), np.column_stack([one, lp]), np.zeros(len(yy)))
        rows.append(dict(model=m, intercept_offset_slope1=c["intercept"], slope=c["slope"], brier_clipped=c["brier"],
                         joint_fit_intercept=float(joint[0]), joint_fit_slope=float(joint[1]),
                         brier_unclipped=float(np.mean((p - yy) ** 2)), n_clipped=int(((p < 1e-6) | (p > 1 - 1e-6)).sum()),
                         p_min=float(p.min()), p_max=float(p.max()), mean_p=float(p.mean())))
    checks["R1_calibration_ucsd_csv_and_REPORT_FINAL_reproduced"] = (f"{len(ref)} of {len(ref)} models; REPORT_FINAL 3-decimal lines identical; "
                                                                 f"calibration_ucsd.csv max abs difference {maxd:.1e}")
    T = pd.DataFrame(rows)
    T.to_csv(out / "c2_calibration.csv", index=False, float_format="%.6f")
    c0 = 12 / 122
    info["brier_constant_12_over_122"] = float(np.mean((c0 - yy) ** 2))
    info["observed_event_rate"] = float(yy.mean())
    (out / "c2_checks.json").write_text(json.dumps(dict(checks=checks, info=info, sources=C.SOURCES), indent=1))
    # the frozen code lines, verbatim with their line numbers
    lines = C.PHASEB_LIB.read_text().splitlines()
    (out / "c2_code_lines.txt").write_text("".join(f"{i:4d}  {lines[i - 1]}\n" for i in range(297, 329)))
    print(json.dumps(checks, indent=1))
    pd.set_option("display.width", 250)
    print(T.to_string(index=False))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
