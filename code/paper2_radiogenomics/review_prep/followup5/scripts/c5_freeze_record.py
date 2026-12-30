"""POST HOC, read-only (follow-up 5, 30 Dec 2026). C5: dated freeze record for the thesis (Appendix A), from the lock
files, the dated read-only copies, DECISIONS_LOG.md, run markers and report headers (not from memory).

For every row the script (stops on any failure):
  - computes the SHA-256 of the frozen item and checks the 8-character prefix given in the table;
  - finds the date / time text in the source file and records its line number.
Times are CET. Lambda instance clocks are UTC (main run: launched 22:10:15 CET by DECISIONS_LOG.md; its a0.log
starts 21:19:01), so instance times are given + 1 h, with the original text kept in the "evidence" column.
No identifier and no patient date is written.
  ~/venvs/gate0/bin/python -I -B c5_freeze_record.py <out_dir>
"""
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common5 as C  # noqa: E402

H, R = C.H, C.R
PF = R / "preregistration_frozen"
DL = R / "DECISIONS_LOG.md"
SPL = H / "paper2_gate0_lambda/gate0v6_20261129_1213/outputs/split"
FP = H / "paper2_final_prelaunch"
FR = H / "paper2_final_results"
RUN = FR / "L2/final_20261218_2210"
MAINLOG = RUN / "runs/final_20261218_2210_main/logs"

# kind, what, date and time (CET), [(item file, prefix)], source file, regex in source
ROWS = [
    ("1 Protocol", "Split v2 (split file) frozen", "29 Nov 2026 13:13:45 (instance clock 12:13:45 UTC)",
     [(SPL / "v2/splits.json", "70c678c8")], SPL / "FINAL.json", r'"frozen": "2026-11-29T12:13:45"'),
    ("1 Protocol", "Protocol v6 frozen (Gate 0 pre-registration; names the split v2 SHA-256 at line 85)",
     "30 Nov 2026 00:11:54", [(PF / "PREREGISTRATION_20261130_001154.md", "36564af1")],
     PF / "SHA256_20261130_001154.txt", r"36564af1.*PREREGISTRATION_20261130_001154\.md"),
    ("1 Protocol", "Interim futility (Gate 1) and longitudinal-loss selection (Gate 2) rules: first fixed in protocol v6 "
     "(line 247), then detailed and frozen", "30 Nov 2026 09:04:05",
     [(PF / "PREREGISTRATION_gates12_20261130_090405.md", "906dbc9f")], PF / "GATES12_FROZEN_20261130_090405.md",
     r"2026-11-30 09:04:05 CET"),
    ("1 Protocol", "Gates 1-2 re-frozen before launch (amendment before the launch)", "30 Nov 2026 11:32:02",
     [(PF / "PREREGISTRATION_gates12_20261130_113202.md", "49c0aa28")], PF / "GATES12_FROZEN_20261130_113202.md",
     r"2026-11-30 11:32:02 CET"),
    ("1 Protocol", "Gates 1-2 re-frozen (preprocessing deadlock fix; version used by the run)", "30 Nov 2026 14:36:37",
     [(PF / "PREREGISTRATION_gates12_20261130_143637.md", "559c78bd")], PF / "GATES12_FROZEN_20261130_143637.md",
     r"2026-11-30 14:36:37 CET"),
    ("1 Protocol", "Addendum on secondary comparisons and strata (before any Gate 1 result)", "1 Dec 2026 11:40:13",
     [(PF / "PREREGISTRATION_gates12_20261201_114013.md", "cbe42173")], PF / "GATES12_FROZEN_20261201_114013.md",
     r"2026-12-01 11:40:13 CET"),
    ("1 Protocol", "Final model specification (stage 6, development part): first freeze", "2 Dec 2026 09:54:31",
     [(PF / "PREREGISTRATION_stage6_20261202_095431.md", "f17146e4")], PF / "STAGE6_FROZEN_20261202_095431.md",
     r"2026-12-02 09:54:31 CET"),
    ("1 Protocol", "Final model specification corrected and re-frozen (nested comparator)", "2 Dec 2026 12:45:41",
     [(PF / "PREREGISTRATION_stage6_20261202_124541.md", "b7bc9727")], PF / "STAGE6_FROZEN_20261202_124541.md",
     r"2026-12-02 12:45:41 CET"),
    ("1 Protocol", "Final model specification re-frozen (launch fix, no rule changed: DECISIONS_LOG line 172)",
     "2 Dec 2026 20:22:29", [(PF / "PREREGISTRATION_stage6_20261202_202229.md", "9352a1df")],
     PF / "STAGE6_FROZEN_20261202_202229.md", r"2026-12-02 20:22:29 CET"),
    ("1 Protocol", "Amendment on segmentation robustness frozen", "4 Dec 2026 09:34:15",
     [(PF / "PREREGISTRATION_amend_20261204_093415.md", "a8a8249f")], PF / "AMEND_FROZEN_20261204_093415.md",
     r"2026-12-04 09:34:15 CET"),
    ("1 Protocol", "Amendment re-frozen (launch fix; text, analyses and rules unchanged: DECISIONS_LOG line 263)",
     "4 Dec 2026 22:58:30", [(PF / "PREREGISTRATION_amend_20261204_225830.md", "46c80c3e")],
     PF / "AMEND_FROZEN_20261204_225830.md", r"2026-12-04 22:58:30 CET"),
    ("1 Protocol", "Addendum of 6-7 Dec (QC failures; E and K-c at the final evaluation) frozen; amendment lock "
     "507f14b8 written (protocol copy e5000994)", "7 Dec 2026 10:06:16 (lock 10:06:17)",
     [(PF / "ADDENDUM_20261207_frozen_20261207_100616.md", "53a1d9cf"),
      (H / "paper2_amend_bundle/inputs/amend_lock.json", "507f14b8"),
      (PF / "PREREGISTRATION_addendum_20261207_100616.md", "e5000994")],
     H / "paper2_amend_bundle/inputs/amend_lock.json", r'"lock_written": "2026-12-07 10:06:17"'),
    ("1 Protocol", "Implementation addendum to the final evaluation frozen", "11 Dec 2026 13:05",
     [(FP / "IMPLEMENTATION_ADDENDUM_2026-12-11.md", "6ab0d187")], DL,
     r"^## 2026-12-11 13:05 CET: implementation addendum approved and frozen"),
    ("2 Models", "Final models (stage 6 refits: radiomics + age, volumes + age, age only; with final_thresholds.json): "
     "hash list written with the stage 6 report", "3 Dec 2026 08:41",
     [(H / "paper2_stage6_results/FINAL/SHA256_final_models.txt", "bf28e0c1"),
      (H / "paper2_stage6_results/FINAL/final_models/radiomics+age__nested.joblib", "d1a42281")],
     H / "paper2_stage6_results/FINAL/REPORT_STAGE6_DEV.md", r"^written 2026-12-03 08:41 on the Mac"),
    ("2 Models", "Frozen decision thresholds written (deterministic re-inference, amendment B)", "5 Dec 2026 17:27:52",
     [(H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json", "731286b4")],
     H / "paper2_amend_results/FINAL/final_thresholds_deterministic.json", r'"written": "2026-12-05 17:27:52"'),
    ("2 Models", "Thresholds and final-model hashes recorded; E / K-c second-stage models frozen", "10 Dec 2026 11:50",
     [(FP / "second_stage/frozen_20261210/SHA256SUMS", "5a7ff086")], DL,
     r"^## 2026-12-10 11:50 CET: approvals of the final evaluation recorded; E / K-c second-stage models frozen"),
    ("3 Evaluation", "Operational specifications fixed before unblinding", "10 Dec 2026 13:10",
     [(FP / "OPERATIONAL_SPECIFICATIONS_2026-12-10.md", "df2ac56e")], DL,
     r"^## 2026-12-10 13:10 CET: operational specifications"),
    ("3 Evaluation", "Supplement to the operational specifications", "11 Dec 2026 07:15",
     [(FP / "OPERATIONAL_SPECIFICATIONS_SUPPLEMENT_2026-12-11.md", "8c1887f1")], DL,
     r"^## 2026-12-11 07:15 CET: supplement to the operational specifications"),
    ("3 Evaluation", "Evaluation lock (first final lock)", "11 Dec 2026 18:57:53",
     [(FP / "final_lock_d66d4cd5_superseded_20261218.json", "d66d4cd5")],
     FP / "final_lock_d66d4cd5_superseded_20261218.json", r'"lock_written": "2026-12-11 18:57:53"'),
    ("3 Evaluation", "Final lock re-written (A0 reference fix; replaces d66d4cd5)", "18 Dec 2026 22:07:09",
     [(FP / "final_lock_ec53fc5f_superseded_20261219.json", "ec53fc5f")],
     FP / "final_lock_ec53fc5f_superseded_20261219.json", r'"lock_written": "2026-12-18 22:07:09"'),
    ("3 Evaluation", "Final lock (Phase B fix; replaces ec53fc5f; lock of the re-run)", "19 Dec 2026 03:31:38",
     [(H / "paper2_final_bundle/inputs/final_lock.json", "941d36c3")], H / "paper2_final_bundle/inputs/final_lock.json",
     r'"lock_written": "2026-12-19 03:31:38"'),
    ("3 Evaluation", "Phase A start: main instance launched", "18 Dec 2026 22:10:15", [], DL,
     r"main `76d57db4…` launched 22:10:15 CET"),
    ("3 Evaluation", "Phase A start: A0 gate passed, blinded inference begins", "18 Dec 2026 22:26:57 (instance 21:26:57 UTC)",
     [], MAINLOG / "a0.log", r"^\[2026-12-18 21:26:57\] A0 6 radiomics environment: PASS"),
    ("3 Evaluation", "Phase A end (PHASE_A written; outputs bound by PHASE_A/SHA256SUMS)",
     "19 Dec 2026 01:04:34 (instance 00:04:34 UTC)", [(RUN / "shared/PHASE_A/SHA256SUMS", "39f697fe")],
     RUN / "shared/PHASE_A/DONE", r"^2026-12-19 00:04:34"),
    ("3 Evaluation", "Phase B first start (once-only marker, first reading of held-out and external labels)",
     "19 Dec 2026 01:27:59", [(FR / "PHASE_B_STARTED", "6b734497")], FR / "PHASE_B_STARTED", r"^2026-12-19 01:27:59"),
    ("3 Evaluation", "Phase B stopped (voxel count written \"13.0\"; REPORT_FINAL not written)", "19 Dec 2026 about 01:39",
     [(FR / "phase_b_final_20261218_2210.console.log", "a02fc71b")], DL, r"It stopped at about 01:39"),
    ("3 Evaluation", "Phase B re-run started (re-run marker)", "19 Dec 2026 09:34:33",
     [(FR / "PHASE_B_RERUN_STARTED", "99440287")], FR / "PHASE_B_RERUN_STARTED", r"^2026-12-19 09:34:33"),
    ("3 Evaluation", "Phase B re-run ended (\"REPORT_FINAL.md written (934 s)\")", "19 Dec 2026 about 09:50",
     [(FR / "phase_b_final_20261218_2210_rerun1.console.log", "ff0aeb85")], DL, r"It ended normally at about 09:50"),
    ("3 Evaluation", "Final report REPORT_FINAL.md (header = re-run start; logged at 10:05)", "19 Dec 2026 09:34 (header)",
     [(FR / "FINAL_final_20261218_2210_rerun1/REPORT_FINAL.md", "2559acc2")],
     FR / "FINAL_final_20261218_2210_rerun1/REPORT_FINAL.md", r"^# REPORT_FINAL: .*\(Phase B, 2026-12-19 09:34\)"),
    ("4 Later", "Accidental displays (held-out label row before 11:12; Paper 1 segmentation row about 12:00); "
     "recorded at 19:30", "18 Dec 2026 before 11:12 and about 12:00", [], DL,
     r"^## 2026-12-18 19:30 CET: two unintended displays"),
    ("4 Later", "Treatment-strata deviation identified (three pre-registered strata never run)", "19 Dec 2026 10:50", [],
     DL, r"^## 2026-12-19 10:50 CET: protocol deviation identified"),
    ("4 Later", "Treatment-strata definitions hashed before computation (post hoc table logged 21 Dec 09:15)",
     "21 Dec 2026 08:58:54", [(FR / "post_hoc_treatment_strata_20261220/RULES.md", "551751ef")], DL,
     r"RULES\.md `551751ef…`, hashed 08:58:54"),
    ("4 Later", "Post hoc ablation amendment frozen, with its code and lock (no DECISIONS_LOG entry)",
     "28 Dec 2026 11:07:17", [(H / "paper2_ablation_bundle/inputs/AMENDMENT_ablation_frozen.md", "d51f8557"),
                              (H / "paper2_ablation_bundle/inputs/ablation_lock.json", "000debd2")],
     H / "paper2_ablation_bundle/inputs/ablation_lock.json", r'"prereg_frozen_at": "2026-12-28 11:07:17 CET"'),
    ("4 Later", "Post hoc ablation code (SHA-256 in the lock)", "28 Dec 2026 11:07:17", [(None, "aedd2d33")],
     H / "paper2_ablation_bundle/inputs/ablation_lock.json", r'"code_sha256": "aedd2d33'),
    ("4 Later", "Post hoc data-error checks (date serials in time since surgery and treatment columns): REVIEW_PREP.md",
     "28 Dec 2026, time UNSURE", [(R / "review_prep/REVIEW_PREP.md", "a2bab198")], R / "review_prep/REVIEW_PREP.md",
     r"^Prepared 28 December 2026"),
    ("4 Later", "Post hoc data-error checks, follow-up 1 (REVIEW_PREP_2.md)", "28 Dec 2026, time UNSURE",
     [(R / "review_prep/followup/REVIEW_PREP_2.md", "bff352ba")], R / "review_prep/followup/REVIEW_PREP_2.md",
     r"^Prepared 28 December 2026"),
    ("4 Later", "Post hoc data-error sensitivity checks, follow-up 2 (REVIEW_PREP_3.md)", "28 Dec 2026, time UNSURE",
     [(R / "review_prep/followup2/REVIEW_PREP_3.md", "bb049d4a")], R / "review_prep/followup2/REVIEW_PREP_3.md",
     r"^Prepared 28 December 2026"),
]


def main(out):
    out = Path(out)
    C.src(DL, "2c0a1583a35395cecb23c34d6bbae8ab18d49b02d26772867f74847a0e707b3e")
    rows = []
    for kind, what, when, items, source, rx in ROWS:
        pref = []
        lines = Path(source).read_text().splitlines()
        for f, p in items:
            if f is None:          # a hash written in the source itself: checked on the matched line below
                if not any(re.search(rx, ln) and p in ln for ln in lines):
                    C.stop(f"{what}: {p} not on the matched line of {source}")
                pref.append(p)
                continue
            s = C.sha(f)
            if not s.startswith(p):
                C.stop(f"{what}: {f} SHA-256 {s[:8]} != {p}")
            C.SOURCES[str(f).replace(str(H), "~")] = s
            pref.append(p)
        hit = [i + 1 for i, ln in enumerate(lines) if re.search(rx, ln)]
        if not hit:
            C.stop(f"{what}: pattern not found in {source}")
        ev = lines[hit[0] - 1].strip()
        rows.append(dict(kind=kind, what=what, date_time_cet=when, sha256_prefix=", ".join(pref) if pref else "-",
                         source=f"{str(source).replace(str(H), '~')}:{hit[0]}",
                         evidence=re.search(rx, ev).group(0)))
        C.SOURCES[str(source).replace(str(H), "~")] = C.sha(source)
    T = pd.DataFrame(rows)
    T.to_csv(out / "c5_freeze_record.csv", index=False)
    print(f"{len(T)} rows; every SHA-256 prefix and every date text verified")
    pd.set_option("display.width", 300)
    pd.set_option("display.max_colwidth", 80)
    print(T[["kind", "date_time_cet", "sha256_prefix", "source"]].to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1])
