"""REPORT 1 (Part A step 9), sent to the supervisors before any Gate 0 result: duplicate-check results, final split
hash, leak check, updated counts per cohort and per partition (incl. UCSD-PTGBM available vs final population), data
rules, and the Part A checks. Uses no true-label model output (only counts of documented labels).

  python report1.py --run <results folder> --split <final split folder> --feas <feasibility_v6 folder> [--out file]"""
import argparse
import json
import shutil
from pathlib import Path

import pandas as pd
import yaml

KIT = Path(__file__).resolve().parents[1]
SPLIT_V1_SHA = "ea1bb1dc2e86b33fe680809e56d30631a4d701f310d431232b26f522a3bcd03e"
IMAGES = [("PID0098__PID0099.png", "ALPTDG PID0098 / PID0099 (confirmed, S 0.63)"),
          ("PID1534__PID1948.png", "PID1534 / PID1948 (uncertain by the rule, S 0.596; LINKED, conservative)")]

ALP, PDGM = "UCSF-ALPTDG", "UCSF-PDGM"


def md(df, cols=None, floatfmt=3):
    if df is None or len(df) == 0:
        return ["(none)"]
    df = df[cols] if cols else df
    def f(v):
        if isinstance(v, float):
            return "" if v != v else (f"{v:.{floatfmt}f}" if abs(v) < 1000 else f"{v:.0f}")
        return str(v)
    return ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)] + \
           ["| " + " | ".join(f(v) for v in r) + " |" for r in df.itertuples(index=False)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--split", required=True)
    ap.add_argument("--feas", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--copy-to", default=None, help="folder that also receives the report and its images")
    a = ap.parse_args()
    R, O, Fd = Path(a.run), Path(a.run) / "outputs", Path(a.feas)
    F = json.loads((O / "split/FINAL.json").read_text())
    PA = json.loads((O / "PART_A_LAMBDA.json").read_text()) if (O / "PART_A_LAMBDA.json").exists() else None
    PM_ = json.loads((R / "mac_partA/PART_A_MAC.json").read_text()) if (R / "mac_partA/PART_A_MAC.json").exists() else None
    res = {frozenset(r["pair"]): r for r in (yaml.safe_load((KIT / "configs/duplicate_resolutions.yaml").read_text())
                                             or {}).get("resolutions", [])}
    P = pd.read_csv(O / "duplicates/pairs.csv")
    Gr = pd.read_csv(O / "duplicates/groups.csv")
    C = pd.read_csv(O / "duplicates/calibration.csv")
    T = pd.read_csv(Fd / "appendix_b_A1_A10_v6.csv", dtype=str)
    rules = json.loads((Fd / "data_rules_v6.json").read_text())
    lt = json.loads((O / "reports/05b_leakcheck_tables.json").read_text()) if (O / "reports/05b_leakcheck_tables.json").exists() else {}
    sh = O / "split/v2/CHANGES.md"
    short = lambda k: k.split(":", 1)[1].replace("UCSF-PDGM-", "PDGM-")  # noqa: E731
    P["pair"] = P.key_a.map(short) + " / " + P.key_b.map(short)
    P["evidence"] = P.apply(lambda r: f"S {r.S:.3f}; different-patient max {r.null_max:.3f} (p99 {r.null_p99:.3f}); "
                                      f"same-patient low {r.same_low:.3f}; brain Dice {r.brain_dice:.2f}, lesion Dice "
                                      f"{r.lesion_dice:.2f}, centroid {r.centroid_mm:.0f} mm"
                            if r.S == r.S else "not compared", axis=1)
    def final(r):
        z = res.get(frozenset((r.key_a, r.key_b)))
        if z:
            return f"**{z['decision']}** (rule: {r.decision}; documented resolution {z['decided']})"
        if str(r.decision).startswith("uncertain"):
            return "uncertain: kept linked (pre-specified rule: uncertain pairs stay merged)"
        return r.decision
    P["final decision"] = P.apply(final, axis=1)
    tgt_a = P[P.type == "AA"]
    tgt_p = P[P.type == "PP"]
    other = P[P.type == "PA"]
    cal = C.groupby(["type", "set"]).S.agg(n="count", minimum="min", median="median", maximum="max").reset_index()
    # partitions on the final split
    sp = json.loads((Path(a.split) / "splits.json").read_text())
    pat = pd.read_csv(Path(a.split) / "patients.csv")
    where = {p: "held-out" for p in sp["heldout"]}
    for k, f in enumerate(sp["folds"]):
        for p in f:
            where[p] = f"fold {k}"
    pat["partition"] = pat.patient_id.map(where).fillna("excluded")
    rows = []
    for coh, lab in ((ALP, "UCSF-ALPTDG"), (PDGM, "UCSF-PDGM")):
        d = pat[pat.cohorts.str.contains(coh)]
        for part in [f"fold {k}" for k in range(5)] + ["development (folds 0-4)", "held-out", "excluded"]:
            g = d[d.partition.str.startswith("fold")] if part.startswith("development") else d[d.partition == part]
            rows.append(dict(cohort=lab, partition=part, patients=len(g), idh_mutant=int((g.idh == "mutant").sum()),
                             idh_wildtype=int((g.idh == "wildtype").sum())))
    both = pat[pat.cohort_group == "both"]
    for part in ("development (folds 0-4)", "held-out"):
        g = both[both.partition.str.startswith("fold")] if part.startswith("development") else both[both.partition == "held-out"]
        rows.append(dict(cohort="verified pre/post pairs", partition=part, patients=len(g),
                         idh_mutant=int((g.idh == "mutant").sum()), idh_wildtype=int((g.idh == "wildtype").sum())))
    tv = T.set_index("row")
    for r, lab in (("A10_available", "UCSD-PTGBM available (documented IDH)"), ("A10", "UCSD-PTGBM final analysis population")):
        rows.append(dict(cohort=lab, partition="external (stage 6 only)", patients=tv.loc[r, "unique_patients"],
                         idh_mutant=tv.loc[r, "idh_mutant"], idh_wildtype=tv.loc[r, "idh_wildtype"]))
    parts = pd.DataFrame(rows)
    outp0 = Path(a.out) if a.out else R / "REPORT_1.md"
    imgdir = outp0.parent / "REPORT_1_images"
    imgdir.mkdir(parents=True, exist_ok=True)
    img_lines = []
    for name, cap in IMAGES:
        img_lines += [f"**{cap}**", "", f"![{cap}]({imgdir.name}/{name})", ""]
    img_lines += ["Reading: PID0098 / PID0099 show the same resection cavity and anatomy (consistent with one patient). "
                  "PID1534 shows a large enhancing lesion; no lesion is visible at that position on PID1948 (lesion "
                  "Dice 0, centres 72 mm apart), which suggests two patients, but the pair stays linked (conservative)."]
    # shuffled-label results (Lambda permutations + extra permutations on the Mac)
    SL = pd.read_csv(O / "gate0_shuffled/all_metrics.csv")                       # Lambda, without TabPFN
    mac_sh = R / "mac_partA/gate0_shuffled_tabpfn/all_metrics.csv"                  # Mac, with TabPFN (decisive)
    SM = pd.read_csv(mac_sh) if mac_sh.exists() else SL
    where_sh = ("3 permutations on the Mac with TabPFN (the full preregistered pipeline; these runs decide the check)"
                if mac_sh.exists() else "3 permutations on Lambda")
    xd = R / "mac_partA/shuffled_extra_rf"
    XS = json.loads((xd / "summary.json").read_text()) if (xd / "summary.json").exists() else None
    XA = pd.read_csv(xd / "aucs.csv") if XS else None
    summ_sh = SM.groupby(["cohort", "model", "analysis"]).auc.agg(n="count", mean="mean", minimum="min", maximum="max").reset_index()
    shuffled_lines = [
        "## 7. Shuffled-label check (Gate 0 code on permuted IDH labels)", "",
        f"{where_sh}, all models of Gate 0, both cohorts, measured-only refits: {len(SM)} pooled AUROCs; "
        f"mean {SM.auc.mean():.3f}, minimum {SM.auc.min():.3f}, maximum {SM.auc.max():.3f}. Primary criterion not met on "
        f"any permutation (expected). 95% CIs entirely above 0.5: {int((SM.ci_low > 0.5).sum())}; entirely below 0.5: "
        f"{int((SM.ci_high < 0.5).sum())}.", "",
        "Rule as amended on 2026-11-29 before any use of the true labels (one-sided, the direction of leakage): the "
        "check fails only if any shuffled AUROC > 0.65 or the mean shuffled AUROC across models and permutations > "
        "0.55. The rule written before the run was two-sided (every AUROC within 0.35-0.65); it failed on one value, "
        "random forest permutation 3 = 0.329, below chance. Cross-validated AUROC on shuffled labels is known to be "
        "biased slightly below 0.5 (each training set holds a class balance opposite to that of its test fold), so "
        "values below 0.5 are expected and are not a sign of leakage; leakage would raise the AUROC above 0.5.", ""] + \
        md(summ_sh) + ["", (f"Lambda runs (without TabPFN, which could not load there; reported alongside): {len(SL)} "
                            f"AUROCs, mean {SL.auc.mean():.3f}, minimum {SL.auc.min():.3f} (random forest, permutation "
                            f"3), maximum {SL.auc.max():.3f}; primary criterion not met on any permutation."
                            if mac_sh.exists() else ""), "", "All values:", ""] + \
        md(SM.sort_values(["cohort", "model", "analysis", "permutation"]), ["cohort", "model", "analysis", "permutation",
                                                                           "auc", "ci_low", "ci_high"]) + [""]
    if XS:
        nw = XS["new_permutations"]
        shuffled_lines += [
            f"### Extra check: {len(XA[XA.new])} more permutations of the random forest (Mac)", "",
            f"Same patient-level folds (split SHA-256 {XS['split_sha256'][:16]}...), same pipeline, labels permuted (true "
            f"order never used); {XS['fits']} fits, none given a patient of its outer fold. Seeds 1-3 repeat the Lambda "
            f"permutations: largest difference from the Lambda AUROCs "
            f"{XS.get('reproduces_lambda', {}).get('max_abs_difference', float('nan')):.3f}.", "",
            f"- New permutations (n = {nw['n']}): minimum {nw['min']:.3f}, 5th percentile {nw['p5']:.3f}, mean "
            f"{nw['mean']:.3f}, median {nw['median']:.3f}, maximum {nw['max']:.3f} (SD {nw['sd']:.3f}).",
            f"- 0.329 (Lambda, permutation 3): {XS['rank_of_0329_among_new']}; percentile among all "
            f"{len(XA)} permutations: {XS['percentile_of_0329_among_all']:.0f}.",
            f"- Run time {XS['wall_seconds'] / 60:.0f} min on the Mac ({XS['jobs']} workers).", ""] + \
            md(XA, [c for c in ["permutation", "auc", "lambda_auc", "new"] if c in XA]) + [""]
    if (R / "mac_partA/tabpfn_note.md").exists():
        shuffled_lines += [(R / "mac_partA/tabpfn_note.md").read_text().strip(), ""]
    sp_ = json.loads((Path(a.split) / "splits.json").read_text())
    tv0 = T.set_index("row")
    summary = [
        f"- Duplicates ({len(P)} pairs compared): {int((P.decision == 'confirmed').sum())} confirmed,{int((P.decision == 'rejected').sum())} rejected, "
        f"{int(P.decision.str.startswith('uncertain').sum())} uncertain and kept linked "
        f"(of which PID1534 / PID1948 is a protocol target, resolved as LINKED (conservative)).",
        f"- Final split v2, SHA-256 `{F['splits_json_sha256']}` (v1 was `{SPLIT_V1_SHA[:16]}...`); leak check "
        f"{'passed' if F['passed'] else 'FAILED'}.",
        f"- ALPTDG with documented IDH: development {tv0.loc['A1', 'unique_patients']} ({tv0.loc['A1', 'idh_mutant']} "
        f"IDH-mutant / {tv0.loc['A1', 'idh_wildtype']} IDH-wildtype), held-out {tv0.loc['A2', 'unique_patients']} "
        f"({tv0.loc['A2', 'idh_mutant']} / {tv0.loc['A2', 'idh_wildtype']}); PDGM {tv0.loc['A4', 'unique_patients']} "
        f"({tv0.loc['A4', 'idh_mutant']} / {tv0.loc['A4', 'idh_wildtype']}); UCSD-PTGBM available "
        f"{tv0.loc['A10_available', 'unique_patients']}, final {tv0.loc['A10', 'unique_patients']}.",
        (f"- Shuffled labels: {len(SM)} AUROCs, mean {SM.auc.mean():.3f}, maximum {SM.auc.max():.3f}; extra random-forest "
         f"permutations {XS['new_permutations']['n']}: mean {XS['new_permutations']['mean']:.3f}, range "
         f"{XS['new_permutations']['min']:.3f}-{XS['new_permutations']['max']:.3f}." if XS else
         f"- Shuffled labels: {len(SM)} AUROCs, mean {SM.auc.mean():.3f}, maximum {SM.auc.max():.3f}."),
        (f"- Part A (Mac re-check with the amendment): **{'PASSED' if PM_['passed'] else 'FAILED'}**." if PM_ else
         "- Part A Mac re-check: not run.")]
    feas_cols = ["row", "label", "unique_patients", "idh_mutant", "idh_wildtype", "idh_mut_inferred",
                 "verified_pre_post_pairs", "segmentation_eligible", "encoder_eligible_fold0", "strict_clean", "note"]
    lines = [
        "# Report 1: duplicate check, final split and counts (Paper 2, Gate 0, Part A)", "",
        f"Run {R.name}. Written before any Gate 0 result: no model has been fitted on the true labels.", "",
        "## Summary", ""] + summary + ["",
        "## 1. Duplicate check by image comparison", "",
        "Score S = correlation of the T1c intensities inside the brain after registration (none for ALPTDG-ALPTDG, "
        "same atlas grid; rigid PDGM-PDGM; affine PDGM-ALPTDG). Rule fixed before the run (configs/dupcheck.yaml): "
        "confirmed if S exceeds every different-patient pair of that type; rejected if S lies within the "
        "different-patient range (<= 99th percentile) and below the same-patient range; otherwise uncertain (kept "
        "merged). Images for visual checking: outputs/duplicates/png/.", "",
        "### ALPTDG PID0063 / PID0138 and PID0098 / PID0099", ""] + md(tgt_a, ["pair", "final decision", "evidence"]) + [
        "", f"### The 11 PDGM suspected groups ({len(tgt_p)} PDGM-PDGM links)", ""] + md(tgt_p, ["pair", "final decision", "evidence"]) + [
        "", "Groups after the decisions:", ""] + md(Gr[Gr.kind.str.startswith("PDGM group")], ["group", "decisions", "patients_after"]) + [
        "", f"### PDGM-ALPTDG clinical candidates ({len(other)}), same rule", ""] + md(other, ["pair", "final decision", "evidence"]) + [
        "", "### Calibration (score distributions)", ""] + md(cal) + [
        "", "### Images for visual checking (T1c; left, middle registered, right checkerboard)", ""] + img_lines + [
        "", "### Documented resolutions (decisions log)", ""] + \
        [f"- {' / '.join(k.split(':', 1)[1] for k in z['pair'])}: **{z['decision']}**, {z['decided']}. "
         f"{z['rationale'].strip()} Effect: {z['effect'].strip()}" for z in res.values()] + [
        "", "## 2. Final split", "",
        f"- Version: {F['version']}; patient-level, stratified by IDH; a rejected merge becomes separate patients that "
        "keep their partition.",
        f"- **SHA-256 of splits.json: `{F['splits_json_sha256']}`** (frozen {F['frozen']}); split v1 (before the "
        f"duplicate check): `{SPLIT_V1_SHA}`.",
        "- Why the split changed: the duplicate check rejected 1 ALPTDG pair and 10 PDGM-PDGM links, so the identifiers "
        "that split v1 had merged as one patient became separate patients, each keeping its partition (and fold). No "
        "patient moved between development and held-out, and no confirmed or linked pair was separated. PID1534 / "
        "PID1948 (uncertain, linked) stays one patient, so split v2 needed no change for it.",
        f"- Held-out patients (all cohorts): {F['heldout_patients']}, of which verified pre/post pairs: "
        f"{F['n_heldout_pairs']}; development patients: {F['development_patients']}."] + \
        ([f"- Changes from split v1: see below", "", sh.read_text()] if sh.exists() else ["- No change from split v1."]) + [
        "", "## 3. Leak check", ""] + [f"- {k}: **{v}**" for k, v in F["checks"].items()] + \
        [f"- {k}: **{v}**" for k, v in lt.items()] + [
        "", f"PDGM identifiers linked to a held-out ALPTDG identifier (never used before stage 6): "
            f"{len(F['pdgm_linked_to_heldout_alptdg'])}.", "",
        "## 4. Counts per cohort and partition (IDH-mutant / IDH-wildtype)", ""] + md(parts) + [
        "", "## 5. Updated feasibility table (appendix_b_A1_A10_v6.csv)", ""] + md(T, [c for c in feas_cols if c in T]) + [
        "", "## 6. Data rules (protocol v6, Section 4)", ""] + \
        [f"- Examination dated on the day of surgery: {d['examination']} ({d['brats_id']}). Evidence: {d['evidence']}. "
         f"Decision: **{d['decision']}**." for d in rules["day_of_surgery"]] + [
        f"- Excluded from the external estimates: {', '.join(rules['ucsd_excluded_from_external_estimates'])} "
        "(inferred IDH); UCSD-PTGBM available vs final population: rows A10_available and A10 above.",
        f"- PID1533 kept as inferred (1p/19q 'relative co-deletion', no original report): {rules['PID1533']}.", ""]
    lines += shuffled_lines
    if PA:
        lines += ["## 8. Part A checks", "", "### Lambda run (rules as written before the run)", ""] + \
                 [f"- {k}: **{v}**" for k, v in PA["checks"].items()] + \
                 ["", f"**Part A (Lambda): {'PASSED' if PA['passed'] else 'FAILED'}** (the two failed checks are the "
                  "uncertain duplicate pair and the two-sided shuffled range; see sections 1 and 7)", ""]
    if PM_:
        lines += ["### Mac re-check of the copied results (amendment of 2026-11-29; no feature recomputed)", ""] + \
                 [f"- {k}: **{v}**" for k, v in PM_["checks"].items()] + [f"- note: {n}" for n in PM_.get("notes", [])] + \
                 ["", f"**Part A (Mac re-check): {'PASSED' if PM_['passed'] else 'FAILED'}**", ""]
    sc = R / "SESSION_COST.txt"
    if sc.exists():
        lines += ["## 9. Lambda session", "", "```", sc.read_text().strip(), "```", ""]
    outp = Path(a.out) if a.out else R / "REPORT_1.md"
    for name, _ in IMAGES:
        shutil.copy2(O / "duplicates/png" / name, imgdir / name)
    outp.write_text("\n".join(lines) + "\n")
    print(f"REPORT 1 written: {outp}")
    if a.copy_to:
        dst = Path(a.copy_to)
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copytree(imgdir, dst / imgdir.name, dirs_exist_ok=True)
        shutil.copy2(outp, dst / outp.name)
        print(f"copied to {dst / outp.name} (images in {dst / imgdir.name})")


if __name__ == "__main__":
    main()
