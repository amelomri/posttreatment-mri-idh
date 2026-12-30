"""POST HOC, descriptive (review preparation, follow-up 3 of 28 Dec 2026), P1.3: development stability per individual
seed model and for the seed mean (RT-Transformer + age, imaging-only) next to radiomics + age (Gate 0 nested pipeline,
one model per outer fold). Saved outputs only: the ablation analysis of 28 Dec 2026 (~/paper2_ablation_results/ANALYSIS,
analyse_ablation.py, whose own reproduction checks passed) and follow-up 1 (imaging_only_stability.csv). No model,
no inference, no fitting.
Reproduction first (stops on any difference): the seed-mean rows (arm A, imaging-only, radiomics + age; development;
frozen development per-fold threshold rule; independent and out-of-fold masks) of the ablation analysis equal the
development rows of follow-up 1 (REVIEW_PREP_2.md section 3.3), column by column.
  python3 -I -B p1c_development.py <out_dir>
"""
import csv
import json
import statistics as st
import sys
from pathlib import Path

H = Path.home()
A = H / "paper2_ablation_results/ANALYSIS"
F1 = H / "paper2_radiogenomics/review_prep/followup/imaging_only_stability.csv"
MODELS = {"armA": "RT-Transformer + age", "imaging_only": "RT-Transformer, imaging only",
          "radiomics+age__nested": "Radiomics + age (nested)"}
RULE = "development per-fold (frozen development rule)"
COLS = ["n", "n_mut", "auroc_expert", "auroc_auto", "auroc_diff", "mean_abs_dp_ci", "abs_dlogit_median", "crossings",
        "corrections", "new_errors"]


def rd(p):
    return list(csv.DictReader(open(p)))


def main(out):
    out = Path(out)
    checks = {}
    seedmean = [r for r in rd(A / "stability_seed_mean.csv") if r["model"] in MODELS]
    ref = {(r["mask_source"], r["model"]): r for r in rd(F1) if r["cohort"] == "development" and r["threshold_rule"] == RULE}
    bad = []
    for r in seedmean:
        f = ref[(r["mask_source"], r["model"])]
        for c in COLS:
            a, b = r[c], f[c]
            try:
                same = abs(float(a) - float(b)) < 5e-7
            except ValueError:
                same = a == b
            if not same:
                bad.append((r["mask_source"], r["model"], c, a, b))
    checks["seed_mean_rows_equal_followup1_development_rows"] = dict(rows=len(seedmean), mismatches=len(bad))
    if bad:
        sys.exit(f"STOP: {bad[:5]}")
    rows = []
    for r in seedmean:
        rows.append(dict(mask_source=r["mask_source"], model=MODELS[r["model"]],
                         unit="seed mean (as reported)" if r["model"] != "radiomics+age__nested" else "5 fold models, out of fold (as reported)",
                         n=r["n"], mean_abs_dp=float(r["abs_dp_mean"]), mean_abs_dp_ci=r["mean_abs_dp_ci"],
                         median_abs_dlogit=float(r["abs_dlogit_median"]), crossings=r["crossings"],
                         corrections=r["corrections"], new_errors=r["new_errors"], auroc_change=r["auroc_diff"]))
    for r in rd(A / "stability_per_seed.csv"):
        m, s = r["model"].split("|")
        if m in MODELS:
            rows.append(dict(mask_source=r["mask_source"], model=MODELS[m], unit=f"single seed {s[1:]} (5 fold models pooled)",
                             n=r["n"], mean_abs_dp=float(r["abs_dp_mean"]), mean_abs_dp_ci=r["mean_abs_dp_ci"],
                             median_abs_dlogit=float(r["abs_dlogit_median"]), crossings=r["crossings"],
                             corrections=r["corrections"], new_errors=r["new_errors"], auroc_change=r["auroc_diff"]))
    pf = [r for r in rd(A / "stability_per_fit.csv") if r["model"] in ("armA", "imaging_only")]
    for src in ("indep", "auto"):
        for m in ("armA", "imaging_only"):
            x = [r for r in pf if r["model"] == m and r["mask_source"] == src]
            v = [float(r["mean_abs_dp"]) for r in x]
            lg = [float(r["median_abs_dlogit"]) for r in x]
            rows.append(dict(mask_source=src, model=MODELS[m], unit=f"15 single fits, each on its own outer fold: median (min to max)",
                             n=f"{len(x)} fits", mean_abs_dp=st.median(v), mean_abs_dp_ci=f"{min(v):.3f} to {max(v):.3f}",
                             median_abs_dlogit=st.median(lg), crossings=sum(int(r["crossings"]) for r in x),
                             corrections=sum(int(r["corrections"]) for r in x),
                             new_errors=sum(int(r["new_errors"]) for r in x), auroc_change=""))
    with open(out / "p1c_development.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "p1c_checks.json").write_text(json.dumps(checks, indent=1))
    print(json.dumps(checks, indent=1))
    for r in rows:
        print(r["mask_source"], r["model"][:22], r["unit"][:40], round(r["mean_abs_dp"], 3), r["mean_abs_dp_ci"],
              round(r["median_abs_dlogit"], 3), r["crossings"], f"({r['corrections']}/{r['new_errors']})")


if __name__ == "__main__":
    main(sys.argv[1])
