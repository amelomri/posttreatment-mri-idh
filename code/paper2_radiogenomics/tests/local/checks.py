"""Checks of the local test's outputs (tests/local/run_local_test.sh). Each check raises on a problem.
python tests/local/checks.py <test_folder> manifest|dups|splits|masks|cache|resume|models128|deep_val|phase1|tables"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

T = Path(sys.argv[1]).expanduser()
W = T / "work"


def manifest():
    man = pd.read_csv(W / "manifest.csv", dtype={"patient_key": str})
    n = man.groupby("cohort").size().to_dict()
    assert n == {"UCSF-PDGM": 59, "UCSF-ALPTDG": 120}, n                # ALPTDG: extra files in the folders ignored
    sk = pd.read_csv(W / "manifest_skipped.csv")
    assert set(sk.reason.str.split(" ").str[0]) == {"missing", "excluded"}, sk
    assert (sk.cohort == "UCSF-PDGM").all(), sk
    links = pd.read_csv(W / "patient_links.csv", dtype=str)
    assert len(links) == 17 and links.pdgm_key.str.match(r"UCSF-PDGM-\d{4}$").all(), links   # 3 -> 4 digits
    a = man[man.cohort == "UCSF-ALPTDG"]
    assert set(a.timepoint.astype(int)) == {1, 2} and a.scan_id.str.match(r"UCSF-ALPTDG__1000\d\d_time[12]$").all()
    assert (a.idh == "mutant").sum() == 64 and (a.codel == "codeleted").sum() == 24 and a.idh.isna().sum() == 10, \
        ((a.idh == "mutant").sum(), (a.codel == "codeleted").sum(), a.idh.isna().sum())
    assert a.sex.notna().all() and a.age.notna().all() and a.days_since_surgery.notna().all(), "ALPTDG clinical fields"
    pdg = man[man.cohort == "UCSF-PDGM"]
    assert pdg.sex.notna().all() and pdg.age.notna().all() and "os_days" in pdg, "PDGM clinical fields"
    print("manifest OK:", n, "| links", len(links))


def _planted():
    a, b = (T / "planted_duplicate.txt").read_text().split()
    return a, f"UCSF-PDGM:UCSF-PDGM-{int(b.split('-')[-1]):04d}"


def dups():
    """the planted clinical duplicate is found and passes the image check; the BraTS duplicate (two IDs, one BraTS
    patient) is in suspected_links.csv; every linked pair with survival data passes the clinical rule"""
    import re
    a, b = _planted()
    c = pd.read_csv(W / "audit/duplicate_candidates.csv")
    hit = c[((c.key_a == a) & (c.key_b == b)) | ((c.key_a == b) & (c.key_b == a))]
    assert len(hit) == 1 and hit.verdict.iloc[0] == "likely same patient", (a, b, c)
    sus = pd.read_csv(W / "suspected_links.csv")
    pairs = {frozenset(x) for x in zip(sus.key_a, sus.key_b)}
    assert frozenset((a, b)) in pairs, sus
    assert frozenset(("UCSF-ALPTDG:PID0020", "UCSF-ALPTDG:PID0021")) in pairs, sus
    txt = (W / "audit/dups.txt").read_text()
    m = re.search(r"rule check on the mapping sheet: (\d+) of (\d+) linked pairs", txt)
    assert m and m.group(1) == m.group(2) and int(m.group(2)) >= 3, m and m.groups()
    print(f"dups OK: planted pair {a} / {b} found (distance {hit.location_dist.iloc[0]:.3f}); BraTS duplicate "
          f"PID0020/PID0021 found; linked pairs passing the rule {m.group(1)}/{m.group(2)}; other candidates "
          f"{len(c) - 1} ({c.verdict.value_counts().to_dict()})")


def splits():
    import json
    pat = pd.read_csv(W / "patients.csv")
    man = pd.read_csv(W / "manifest.csv", dtype={"patient_key": str})
    links = pd.read_csv(W / "patient_links.csv", dtype=str)
    sp = json.loads((W / "splits.json").read_text())
    ex = set(pat[pat.split == "excluded"].patient_id)
    pid = man.drop_duplicates("patient_key").set_index("patient_key").patient_id
    conflict = {pid["PID0001"]}                                  # wildtype in ALPTDG, codeleted in the linked PDGM
    assert conflict == set(sp["excluded_conflicts"]), (conflict, sp["excluded_conflicts"])
    assert not conflict & set(pat.patient_id), "conflicting patients must not be in patients.csv"
    assert pid["PID0001"] == pid[links[links.alptdg_key == "PID0001"].pdgm_key.iloc[0]], "PDGM link not merged"
    unknown = {pid[k] for k in ("PID0058", "PID0060")}            # no IDH status, no link
    assert unknown == ex, (unknown, ex)
    keys = man.groupby("patient_id").patient_key.nunique()
    assert pid["PID0056"] == pid["PID0057"] and keys[pid["PID0056"]] == 3, "2 ALPTDG -> 1 PDGM not merged"
    assert keys[pid["PID0059"]] == 3, "1 ALPTDG -> 2 PDGM not merged"
    sub = pat.set_index("patient_id").subtype
    assert sub[pid["PID0056"]] == 0 and sub[pid["PID0059"]] == 0, "label from the linked PDGM patient not used"
    both = pat[pat.cohort_group == "both"]
    assert len(both) == 14, len(both)
    a, b = _planted()                                           # suspected duplicates: one patient, not "paired"
    kp = (man.cohort + ":" + man.patient_key.astype(str))
    pa, pb = man.patient_id[kp == a].iloc[0], man.patient_id[kp == b].iloc[0]
    assert pa == pb and pat.set_index("patient_id").cohort_group[pa] == "both_suspected", (pa, pb)
    assert pid["PID0020"] == pid["PID0021"], "BraTS duplicate not merged"
    held = pat[pat.split == "heldout"]
    used = pat[pat.split.str.startswith(("fold", "heldout"))]
    assert 0.15 < len(held) / len(used) < 0.25, len(held) / len(used)
    print("splits OK: excluded", len(ex), "| paired", len(both), "| held out", len(held), "of", len(used),
          "| link chains merged")


def masks():
    real = (T / "real_nnunet_scans.txt").read_text().split()
    for s in real:
        files = sorted(p.name for p in (W / "masks" / s).glob("*.nii.gz"))
        assert files == ["M1_ens.nii.gz"] + [f"M2_f{k}.nii.gz" for k in range(5)], (s, files)
    failed = pd.read_csv(W / "masks" / "masks_failed.csv")
    assert failed.empty, failed
    import nibabel as nib
    from radiogenomics.nnunet_masks import load_probs
    agree = []
    for s in real:   # probs.npz: same voxel order as the masks, argmax = the fold masks, fold mean ~ the ensemble M1
        pr = load_probs(W / "masks" / s / "probs.npz")
        for k in range(5):
            m = np.asanyarray(nib.load(W / "masks" / s / f"M2_f{k}.nii.gz").dataobj)
            am = pr[k].argmax(0)
            fg = (m > 0) | (am > 0)
            agree.append(((am == m)[fg].mean() if fg.any() else 1.0))
        m1 = np.asanyarray(nib.load(W / "masks" / s / "M1_ens.nii.gz").dataobj)
        e = pr.mean(0).argmax(0)
        fg = (m1 > 0) | (e > 0)
        a1 = (e == m1)[fg].mean() if fg.any() else 1.0
        assert a1 > 0.97, (s, a1)
    assert min(agree) > 0.98, agree
    print("masks OK: real nnU-Net masks for", real, f"| probs.npz argmax vs fold masks: min agreement {min(agree):.4f}"
          " (foreground voxels)")


def cache():
    man = pd.read_csv(W / "manifest.csv")
    bad = []
    for _, r in man.iterrows():
        with np.load(W / "cache" / f"{r.scan_id}.npz") as z:
            keys = set(z.files)
            need = {"mask_expert", "mask_M1"} | {f"mask_M2_{k}" for k in range(5)}
            assert need <= keys, (r.scan_id, keys)
            assert "mask_OOF" in keys, r.scan_id                    # PDGM: OOF = M1 (never in BraTS 2024)
            img, m, b = z["image"].astype(np.float32), z["mask_expert"], z["brain"] > 0
            if not (m == 2).any():
                continue
            # edema is bright on T2 or FLAIR (z-scores): aligned. Real low-grade tumours (ALPTDG PID0002) differ
            # little on T2 (+0.16 SD) but clearly on FLAIR (+1.8 SD)
            gap = max(img[c][m == 2].mean() - img[c][b & (m == 0)].mean() for c in (2, 3))
            if not gap > 0.5:
                bad.append((r.scan_id, round(float(gap), 2)))
    assert not bad, f"image and expert mask not aligned: {bad}"
    ov = pd.read_csv(W / "brats_overlap.csv")
    exp = pd.read_csv(T / "expected_brats_overlap.csv").merge(ov, on="scan_id", suffixes=("_exp", ""))
    assert (exp.brats_id_exp == exp.brats_id).all() and (exp.val_fold_exp == exp.val_fold).all(), exp
    assert (ov[~ov.scan_id.isin(exp.scan_id)].brats_id.fillna("") == "").all(), "false BraTS match"
    # patient-level provenance: planted statuses (also for the PDGM scan of a linked patient), all others
    man["key"] = man.cohort + ":" + man.patient_key.astype(str)
    pv = pd.read_csv(T / "expected_provenance.csv")
    o = ov.set_index("scan_id")
    done = set()
    for _, r in pv.iterrows():
        pid = man.patient_id[man.key == r.key].iloc[0]
        for sid in man.scan_id[man.patient_id == pid]:
            assert (o.status[sid], o.oof_mask[sid]) == (r.status, r.oof_mask), (r.key, sid, o.loc[sid].to_dict())
            done.add(sid)
    for pid, g in man[~man.scan_id.isin(done)].groupby("patient_id"):
        want = ("unmatched", "unverified") if (g.cohort == "UCSF-ALPTDG").any() else ("not_in_brats_cohort", "yes")
        for sid in g.scan_id:
            assert (o.status[sid], o.clean[sid], o.oof_mask[sid]) == want + ("M1",), (sid, o.loc[sid].to_dict())
    linked_pdgm = man.scan_id[(man.patient_id == man.patient_id[man.key == "UCSF-ALPTDG:PID0004"].iloc[0])
                              & (man.cohort == "UCSF-PDGM")]
    assert len(linked_pdgm) and (o.status[linked_pdgm] == "no_clean_fold").all(), "PDGM scan did not inherit status"
    k = int(o.oof_mask["UCSF-ALPTDG__PID0004_time1"].split(":")[1])           # cache: mask_OOF = the chosen fold mask
    with np.load(W / "cache" / "UCSF-ALPTDG__PID0004_time1.npz") as z:
        assert (z["mask_OOF"] == z[f"mask_M2_{k}"]).all()
    print("cache OK:", len(man), "scans, images and expert masks aligned; BraTS: all", len(exp), "planted matches "
          "found, no false match; provenance statuses as planted:", o.status.value_counts().to_dict())


def resume():
    """the smoke run went to runs/smoke (not the real run folder) and the resumed run continued at epoch 2"""
    smoke = W / "runs/smoke/E2/proposed/fold0_seed0"
    log = pd.read_csv(smoke / "log.csv")
    assert log.epoch.tolist() == [0, 1, 2], log.epoch.tolist()
    assert not (W / "runs/E2/proposed/fold0_seed0").exists(), "smoke run wrote into the real run folder"
    print("resume OK: smoke epochs", log.epoch.tolist(), "in", smoke)


def models128():
    """every variant at the real crop size (128^3) and batch size (8), forward pass on PyTorch's "meta" device: output
    shapes without allocating memory (on this Mac's CPU a real 128^3 pass needs > 30 GB; on the GPU it does not)"""
    import torch
    from radiogenomics.io_utils import model_config, paths
    from radiogenomics.models import build_model
    P = paths()
    B, S = 8, 128
    meta = dict(device="meta")
    batch = dict(image=torch.empty(B, 5, S, S, S, **meta), regions=torch.empty(B, 6, S, S, S, **meta),
                 present=torch.empty(B, 6, dtype=torch.bool, **meta), desc=torch.empty(B, 6, 4, **meta))
    for v in ["proposed", "abl1_no_region_tokens", "abl2_no_absent_token", "abl6_random_encoder", "B3_resnet18",
              "B4_multitask"]:
        cfg = model_config(v)
        cfg["checkpoint"] = P["nnunet"]["checkpoint"]
        net = build_model(cfg, P["nnunet"]["model_folder"]).eval().to("meta")
        with torch.no_grad():
            out = net(batch)
        assert out["logits"].shape == (B, 3), (v, out["logits"].shape)
        if out.get("z") is not None:
            assert out["z"].shape == (B, cfg["model"]["proj_dim"])
        if out.get("attn") is not None:
            assert out["attn"].shape == (B, 6)
        if "seg" in out:
            assert out["seg"].shape == (B, 5, S, S, S), out["seg"].shape
        print(f"  {v}: OK {tuple(out['logits'].shape)}")
    print("models OK at 128^3")


def deep_val():
    """E5 validation predicts both cohorts (best epoch chosen on ALPTDG); every validation is kept"""
    run = W / "runs/E5/proposed/fold0_seed0"
    v = pd.read_csv(run / "val_predictions.csv")
    assert set(v.cohort) == {"UCSF-PDGM", "UCSF-ALPTDG"}, set(v.cohort)
    a = pd.read_csv(run / "val_all_epochs.csv")
    assert "epoch" in a and len(a) >= len(v)
    import json
    c = json.loads((run / "config.json").read_text())
    assert c["select_on"] == ["UCSF-ALPTDG"] and len(c["env"]["code_hash"]) == 16, c["select_on"]
    print("deep_val OK: E5 validation cohorts", sorted(set(v.cohort)), "| selection on", c["select_on"])


def gate0():
    t = W / "tables"
    g0 = (t / "phase1_gate0.md").read_text()
    assert "Gate 0 verdict: PASS" in g0 or "Gate 0 verdict: FAIL" in g0, g0[:800]
    m = pd.read_csv(t / "phase1_gate0_models.csv")
    assert {"E1", "E2", "E5"} <= set(m.setting), set(m.setting)
    need = {"B_age_logreg__idh", "B_pyradiomics_expert+age_l1_logreg__idh", "B_pyradiomics_expert_l1_logreg__idh",
            "B_volumetric_expert+age_logreg__subtype", "B_cohort_only__idh"}
    assert need <= set(m.model), need - set(m.model)
    idh = m[m.model.str.endswith("__idh")]
    assert idh.idh_auc.notna().all() and idh.get("macro_auc", pd.Series(dtype=float)).isna().all(), idh
    co = m[(m.model == "B_cohort_only__idh")]
    assert set(co.cohort) == {"UCSF-PDGM", "UCSF-ALPTDG", "pooled"}, co
    assert (co[co.cohort != "pooled"].fold_idh_auc_mean.round(6) == 0.5).all(), co     # constant within cohort x fold
    pr = pd.read_csv(t / "phase1_gate0_paired.csv")
    assert len(pr) and (pr.n_patients > 0).all(), pr
    st = pd.read_csv(t / "phase1_gate0_strata.csv")
    assert {"since_surgery", "rt_before", "chemo_before", "on_treatment"} <= set(st.variable), set(st.variable)
    assert (st.level != "unknown").any(), st
    assert "RQ3" not in g0, "RQ3 must not be part of Gate 0"
    rq = pd.read_csv(t / "phase1_rq3_radiomics.csv")
    assert {"all", "clean"} <= set(rq.subset), set(rq.subset)
    print("gate0 OK:", [l for l in g0.splitlines() if "verdict" in l], "| models", m.model.nunique())


def phase1():
    t = W / "tables"
    g1 = (t / "phase1_gate1.md").read_text()
    assert "Gate 1 verdict: best epoch:" in g1, g1[-800:]
    assert "proposed - B4_multitask" in g1 and "proposed - B_pyradiomics_expert+age_l1_logreg__idh" in g1, g1[-800:]
    g2 = (t / "phase1_gate2.md").read_text()
    assert "Gate 2 verdict:" in g2 and "NOT EVALUATED" not in g2, g2[-500:]
    ag = pd.read_csv(t / "phase1_gate2_agreement.csv")
    assert len(ag) and (ag.n > 0).all(), ag
    assert (t / "phase1_report.md").exists()
    print("phase1 OK:", [l for l in (g1 + g2).splitlines() if "verdict" in l])


def tables():
    t = W / "tables"
    main = pd.read_csv(t / "main_results.csv")
    need = {("E2", "proposed"), ("E3", "proposed"), ("E4", "proposed"), ("E5", "proposed"), ("E6", "proposed")}
    have = set(zip(main.setting, main.model))
    assert need <= have, need - have
    assert any(m.startswith("B_pyradiomics") for m in main.model), "classical baselines missing"
    comp = pd.read_csv(t / "comparisons.csv")
    assert len(comp) and comp.primary.any(), comp
    e3 = pd.read_csv(t / "paired_E3.csv")
    assert len(e3), "paired_E3.csv is empty"
    rob = pd.read_csv(t / "robustness_E6.csv")
    assert {"expert", "M1", "OOF", "M20", "M24"} <= set(rob["mask"]), set(rob["mask"])
    print("tables OK:", len(main), "result rows;", len(comp), "comparisons;", len(e3), "paired rows;",
          len(rob), "robustness rows")
    print(main[["setting", "model", "mask", "cohort", "n_scans", "macro_auc", "idh_auc"]].head(12).to_string())


if __name__ == "__main__":
    globals()[sys.argv[2]]()
