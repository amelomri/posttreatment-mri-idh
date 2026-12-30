"""Rehearsal check on the instance (remote/run.sh, before the full queue): reads the rehearsal run folder and writes
REHEARSAL_REPORT.md there. PASSED only if:
  1. the scheduler ended normally (exit 0) and phase 0 passed (environment, checkpoints, inputs, lock, cache, GPU);
  2. the fit (fold 0, seed 0, 2 epochs, real development data) is DONE, its separation audit has no violation, and
     oof_predictions.csv has one row per fold-0 examination with P(IDH-mutant) = p1 + p2 in [0, 1];
  3. GPU peak memory of the fit <= rehearsal.max_peak_gb (one fit per GPU);
  4. projected 150-epoch fit time (seconds of the 2nd epoch x 150, + 30 inner validations) <= max_projected_fit_minutes;
  5. both deterministic passes (eligible, independent) are DONE on the rehearsal patients: detinf_predictions.csv has
     rows for the expert and the automatic conditions, one per fit, and the repeated-pass floor <= floor_tolerance.
  python -m g12.rehearsal_check --run <rehearsal run folder> --scheduler-exit <rc> --seconds <s>   (exit 0 = PASSED)"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from .common import cfg, now, read_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--scheduler-exit", type=int, required=True)
    ap.add_argument("--seconds", type=float, default=float("nan"))
    a = ap.parse_args()
    R, C = Path(a.run), cfg()
    H = C["rehearsal"]
    res, info = [], []

    def chk(name, ok, detail=""):
        res.append((name, bool(ok), detail))

    Q = read_json(R / "queue.json") if (R / "queue.json").exists() else {"jobs": {}}
    chk("scheduler ended normally (exit 0) and phase 0 passed", a.scheduler_exit == 0 and Q.get("phase0_done"),
        f"exit {a.scheduler_exit}; phase0_done {Q.get('phase0_done')}")
    fits = [j for j in Q["jobs"].values() if j["kind"] == "train"]
    posts = [j for j in Q["jobs"].values() if j["kind"] == "post"]
    chk("one fit and two passes queued", len(fits) == 1 and len(posts) == 2, f"{len(fits)} fits, {len(posts)} passes")
    if fits:
        d = R / "jobs" / fits[0]["id"]
        done = (d / "DONE").exists()
        au = read_json(d / "audit.json") if (d / "audit.json").exists() else {"violation": True}
        chk(f"fit {fits[0]['id']} DONE, separation audit clean", done and not au["violation"],
            f"DONE {done}; violation {au.get('violation')}")
        if (d / "oof_predictions.csv").exists():
            O = pd.read_csv(d / "oof_predictions.csv")
            p = O.p1 + O.p2
            n_exp = len(au.get("outer_patients", []))
            chk("out-of-fold predictions written, P(IDH-mutant) in [0, 1]",
                len(O) > 0 and bool(((p >= 0) & (p <= 1)).all()) and O.patient_id.nunique() == n_exp,
                f"{len(O)} rows, {O.patient_id.nunique()} patients (outer fold: {n_exp})")
        else:
            chk("out-of-fold predictions written", False, "oof_predictions.csv missing")
        m = read_json(d / "metrics.json") if (d / "metrics.json").exists() else {}
        pk = m.get("gpu_peak_gb", float("nan"))
        chk("GPU peak memory of one fit", pk == pk and pk <= H["max_peak_gb"], f"{pk:.1f} GB (limit {H['max_peak_gb']})")
        L = pd.read_csv(d / "log.csv") if (d / "log.csv").exists() else pd.DataFrame()
        if len(L) >= 2:
            sec = float(L.sec.iloc[-1])
            proj = (sec * C_epochs() + 30 * 10) / 60
            chk("projected 150-epoch fit time", proj <= H["max_projected_fit_minutes"],
                f"{sec:.1f} s per epoch -> about {proj:.0f} min per fit (arm A logged 39.5 min; limit "
                f"{H['max_projected_fit_minutes']})")
            info.append(f"projected fit: {proj:.0f} min; 15 fits about {15 * proj / 60:.1f} h")
        else:
            chk("projected 150-epoch fit time", False, "log.csv has fewer than 2 epochs")
    for j in posts:
        d = R / "jobs" / j["id"]
        ok = (d / "DONE").exists() and (d / "detinf_predictions.csv").exists()
        det = ""
        if ok:
            P = pd.read_csv(d / "detinf_predictions.csv")
            s = read_json(d / "detinf_summary.json")
            auto = "indep" if j["scope"] == "independent" else "auto"
            conds = set(P.condition)
            ok = ("expert" in conds and auto in conds and s["floor_max"] <= C["detinf"]["floor_tolerance"]
                  and {"variant", "seed", "model_fold", "model_job"} <= set(P.columns))
            det = (f"{len(P)} rows ({P.patient_id.nunique()} patients), conditions {len(conds)}, floor max "
                   f"{s['floor_max']:.1e}, expert vs stored out-of-fold max {s['vs_stored_max']:.3f}")
        chk(f"pass {j['scope']} DONE with expert + automatic conditions, one row per fit", ok, det)
    passed = all(ok for _, ok, _ in res)
    md = [f"# REHEARSAL REPORT ({now()})", "", f"**Rehearsal: {'PASSED' if passed else 'FAILED'}**"
          + ("" if passed else " (the full queue is NOT started)"), "",
          f"Rehearsal run folder: {R.name}; wall time {a.seconds / 60:.1f} min (environment excluded).", "",
          "| check | result | detail |", "|---|---|---|"]
    md += [f"| {n} | {'PASS' if ok else 'FAIL'} | {d} |" for n, ok, d in res]
    md += [""] + [f"- {x}" for x in info]
    (R / "REHEARSAL_REPORT.md").write_text("\n".join(md) + "\n")
    print("\n".join(md), flush=True)
    sys.exit(0 if passed else 1)


def C_epochs():
    from .common import variant_config
    return variant_config(cfg()["ablations"][0])["train"]["epochs"]


if __name__ == "__main__":
    main()
