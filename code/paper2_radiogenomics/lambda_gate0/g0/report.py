"""Final report of the Lambda preparation run: outputs/REPORT.md = stage status + timings + every stage report."""
from pathlib import Path

from .common import OUT, now, write_md

ORDER = ["09_part_a", "00_system", "01_split_v1", "01_data_alptdg", "01_data_pdgm", "04_image_checks_ALPTDG",
         "04_image_checks_PDGM", "05_extraction_ALPTDG", "05_extraction_PDGM", "03_duplicates", "03b_split",
         "03c_split_final", "05_tables", "05b_leakcheck_tables"]


def main():
    st = OUT.parent / "state"
    done = sorted(p.stem for p in st.glob("*.done")) if st.exists() else []
    failed = sorted(p.stem for p in st.glob("*.failed")) if st.exists() else []
    lines = ["# Gate 0 preparation on Lambda (protocol v6, Part A): report", "", f"written {now()}", "",
             "STRICT RULE respected by construction: no model was fitted on the true IDH labels, no AUROC or class "
             "statistic was computed with them; the held-out sets were never read (Gate 0 reads only *_dev tables).",
             "", f"Stages done: {', '.join(done) or 'none'}", f"Stages FAILED: {', '.join(failed) or 'none'}", ""]
    t = OUT / "timings.tsv"
    if t.exists():
        lines += ["## Stage timings", "", "| stage | status | minutes |", "|---|---|---|"] + \
                 [f"| {a} | {b} | {c} |" for a, b, c in (l.split("\t") for l in t.read_text().splitlines() if l.count("\t") == 2)]
    for name in ORDER:
        p = OUT / "reports" / f"{name}.md"
        if p.exists():
            lines += ["", "---", "", p.read_text()]
    for sub in ("gate0_selftest", "gate0_shuffled"):
        p = OUT / sub / "report.md"
        if p.exists():
            lines += ["", "---", "", p.read_text()]
    write_md(OUT / "REPORT.md", lines)


if __name__ == "__main__":
    main()
