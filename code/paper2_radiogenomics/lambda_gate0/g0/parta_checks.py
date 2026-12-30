"""Part A verdict of the Lambda run (protocol v6): every check of steps 3 and 6 in one place.

  python -m g0.parta_checks      -> outputs/PART_A_LAMBDA.json, reports/09_part_a.md (PASSED / FAILED)
  python -m g0.parta_checks --mac   re-check on the Mac of the copied results (no recomputation of features), with the
                                    amendment of 2026-11-29: documented duplicate resolutions (configs/
                                    duplicate_resolutions.yaml) and the one-sided shuffled rule incl. the extra
                                    permutations -> <run>/mac_partA/PART_A_MAC.json and 09_part_a_mac.md; the copied
                                    Lambda outputs are not modified
The Mac completes Part A (counts, data rules, PREREGISTRATION, commit, lock): mac/3_finalize_part_a.sh refuses to
continue unless this verdict is PASSED."""
import argparse
import json
import tarfile

import pandas as pd

from .common import ALP, FROZEN, OUT, PDGM, cfg, now, out, write_md

STAGES = ["setup_env", "split_v1", "verify_alptdg", "imgcheck_alptdg", "extract_alptdg", "verify_pdgm",
          "imgcheck_pdgm", "extract_pdgm", "dupcheck", "resplit", "leakcheck_split", "tables", "leakcheck_tables",
          "gate0_selftest", "gate0_shuffled"]


def jload(p):
    p = out(p)
    return json.loads(p.read_text()) if p.exists() else None


def resolutions():
    """documented resolutions of uncertain targets: {frozenset(key_a, key_b): resolution}"""
    p = cfg("duplicate_resolutions.yaml") or {}
    return {frozenset(r["pair"]): r for r in p.get("resolutions", [])}


def undecided_targets(res):
    """protocol targets (ALPTDG-ALPTDG pairs and PDGM-PDGM links) still uncertain after the documented resolutions"""
    P = pd.read_csv(out("duplicates/pairs.csv"))
    T = P[P.type.isin(["AA", "PP"])]
    unc = T[T.decision.str.startswith("uncertain")]
    return T, [f"{r.key_a} ~ {r.key_b}" for r in unc.itertuples() if frozenset((r.key_a, r.key_b)) not in res], \
        [f"{r.key_a} ~ {r.key_b}: {res[frozenset((r.key_a, r.key_b))]['decision']}" for r in unc.itertuples()
         if frozenset((r.key_a, r.key_b)) in res]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mac", action="store_true")
    mac = ap.parse_args().mac
    st = OUT.parent / "state"
    C, notes = {}, []
    if mac:                                       # the Lambda state folder is not copied: stage status from timings.tsv
        tm = pd.read_csv(out("timings.tsv"), sep="\t", header=None, names=["stage", "status", "minutes"])
        done = dict(zip(tm.stage, tm.status))
    for s in STAGES:
        if mac and s == "gate0_shuffled":
            sp = [out(f"gate0_shuffled/perm_{k}/metrics.csv").exists() for k in cfg("gate0.yaml")["shuffled_test"]["permutation_seeds"]]
            C["stage gate0_shuffled ran to completion (all permutations written; verdict re-evaluated below)"] = \
                all(sp) and out("gate0_shuffled/all_metrics.csv").exists()
        elif mac:
            C[f"stage {s} done"] = done.get(s) == "done"
        else:
            C[f"stage {s} done"] = (st / f"{s}.done").exists()
    man = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    for tag, coh in (("ALPTDG", ALP), ("PDGM", PDGM)):
        n_man = int((man.cohort == coh).sum())
        if mac:                                   # copied as one archive per cohort (remote/pipeline.sh); read, not unpacked
            with tarfile.open(OUT / "features" / f"parts_{tag}.tar.gz") as tf:
                n_ok = sum(1 for m in tf.getmembers() if m.isfile() and m.name.endswith(".json"))
        else:
            n_ok = len(list(out(f"features/parts/{tag}").glob("*.json")))
        C[f"features extracted {tag}: {n_ok} of {n_man} examinations (>= 95%)"] = n_ok >= 0.95 * n_man
        f = out(f"reports/extraction_failed_{tag}.csv")
        if f.exists():
            fl = pd.read_csv(f)
            if len(fl):
                notes.append(f"{tag}: {len(fl)} examinations failed: " + "; ".join(fl.head(10).astype(str).agg(" ".join, axis=1)))
    d = jload("duplicates/summary.json")
    C["duplicate check ran on the full calibration (not quick)"] = bool(d) and not d.get("quick", True)
    C["duplicate check: ALPTDG PID0063/PID0138 and PID0098/PID0099 and the 11 PDGM groups examined"] = \
        bool(d) and d["alptdg_pairs"] == 2 and d["pdgm_groups"] == 11
    if mac:
        T, und, resolved = undecided_targets(resolutions())
        C[f"duplicate check: every target ({len(T)}) decided: confirmed, rejected, or uncertain resolved by documented "
          f"conservative linking ({'; '.join(resolved) or 'none'})"] = bool(d) and not und
        notes += [f"undecided target: {u}" for u in und]
    else:
        C["duplicate check: every target recorded as confirmed or rejected (none uncertain)"] = \
            bool(d) and d["targets_undecided"] == 0
    f = jload("split/FINAL.json")
    C["final split frozen (SHA-256) and leak check passed"] = bool(f) and f["passed"]
    t = jload("reports/05b_leakcheck_tables.json")
    C["no held-out or excluded patient in any Gate 0 input table"] = bool(t) and all(t.values())
    s = jload("gate0_selftest/checks.json")
    C["self-test: selection fitted on training folds only, planted leak not learned, positive control learned"] = \
        bool(s) and all(v for v in s.values() if isinstance(v, bool))
    sh = jload("gate0_shuffled/checks.json")
    MAC = OUT.parent / "mac_partA"
    if mac:     # TabPFN did not load on Lambda: self-test and shuffled runs repeated on the Mac with the full pipeline
        ms = MAC / "gate0_selftest_tabpfn/checks.json"
        s2 = json.loads(ms.read_text()) if ms.exists() else None
        C["self-test repeated on the Mac with TabPFN in the nested pipeline: all checks passed"] = \
            bool(s2) and all(v for v in s2.values() if isinstance(v, bool))
        notes.append("Lambda self-test (without TabPFN): " + ("passed" if s and all(v for v in s.values() if isinstance(v, bool)) else "FAILED"))
        mh = MAC / "gate0_shuffled_tabpfn/checks.json"
        sh = json.loads(mh.read_text()) if mh.exists() else None
    extra = None
    if mac:
        from .gate0 import shuffled_checks
        mm = MAC / "gate0_shuffled_tabpfn/all_metrics.csv"
        M = pd.read_csv(mm) if mm.exists() else None
        if M is None:
            raise SystemExit("no Mac shuffled run with TabPFN (mac_partA/gate0_shuffled_tabpfn): run it first")
        fits = pd.concat([pd.read_csv(f) for f in sorted((MAC / "gate0_shuffled_tabpfn").glob("perm_*/fits.csv"))])
        C["TabPFN in the Mac shuffled runs: own descriptive model present and a candidate of the nested pipeline"] = bool(
            "radiomics+age__tabpfn" in set(M.model) and "inner_auc_tabpfn" in fits.columns
            and fits[fits.model.str.endswith("__nested")].inner_auc_tabpfn.notna().all())
        L = pd.read_csv(out("gate0_shuffled/all_metrics.csv"))
        notes.append(f"Lambda shuffled runs (without TabPFN, {len(L)} AUROCs): mean {L.auc.mean():.3f}, minimum "
                     f"{L.auc.min():.3f}, maximum {L.auc.max():.3f}; under the one-sided rule: "
                     f"{'pass' if (L.auc.max() <= 0.65 and L.auc.mean() <= 0.55) else 'FAIL'}")
        inp = {k.replace("input check: ", "", 1): v for k, v in (sh or {}).get("checks", {}).items()
               if k.startswith("input check: ")}
        xd = OUT.parent / "mac_partA/shuffled_extra_rf"
        X = json.loads((xd / "summary.json").read_text()) if (xd / "summary.json").exists() else None
        xa = pd.read_csv(xd / "aucs.csv") if X else None
        xs = cfg("gate0.yaml")["shuffled_test"]["extra_permutations"]
        want = set(range(xs["seeds"][0], xs["seeds"][1] + 1))
        C[f"extra shuffled permutations ({xs['model']}, seeds {xs['seeds'][0]}-{xs['seeds'][1]}): run on the final "
          "split, separation audit passed"] = bool(X) and X["separation_audit"]["violations"] == 0 and \
            want <= set(xa.permutation) and X["split_sha256"] == (f or {}).get("splits_json_sha256")
        extra = xa[xa.permutation.isin(want)].auc.to_numpy() if X else None
        SC, sok, _ = shuffled_checks(M, inp, bool(sh) and all(v for k, v in sh["checks"].items()
                                                                if k.startswith("separation audit")), extra)
        for k, v in SC.items():
            if not k.startswith("(reported"):
                C[f"shuffled labels (one-sided rule): {k}"] = v
            else:
                notes.append(k)
    else:
        C["shuffled labels (3 permutations): every AUROC near 0.5; no patient in two folds; no excluded patient"] = \
            bool(sh) and sh["passed"]
    ok = all(C.values())
    res = dict(written=now(), passed=ok, checks=C, notes=notes,
               split_sha256=f["splits_json_sha256"] if f else None, split_folder=f["split_folder"] if f else None)
    where = "Mac re-check, amendment of 2026-11-29" if mac else "Lambda"
    jp = OUT.parent / "mac_partA/PART_A_MAC.json" if mac else out("PART_A_LAMBDA.json")
    mp = OUT.parent / "mac_partA/09_part_a_mac.md" if mac else out("reports/09_part_a.md")
    jp.parent.mkdir(parents=True, exist_ok=True)
    jp.write_text(json.dumps(res, indent=1))
    write_md(mp, [f"# Part A checks ({where})", "", now(), ""] +
             [f"- {k}: **{v}**" for k, v in C.items()] + [""] + [f"- note: {n}" for n in notes] +
             ["", f"**PART A ({where}) {'PASSED' if ok else 'FAILED: stop and report'}**",
              f"final split SHA-256: {res['split_sha256']}"])
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
