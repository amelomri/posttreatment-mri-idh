"""Step 3.3: split update after the duplicate check (rule: configs/dupcheck.yaml, split_update; minimal change).

  python -m g0.resplit
No rejected link -> the frozen split (v1) stays current (outputs/split/CURRENT -> frozen folder).
Rejected links -> outputs/split/v2/: the links are removed from suspected_links.csv and the patients rebuilt with the
project's own code (radiogenomics.splits.build_patients). A patient that falls apart keeps its patient ID for the part
holding its smallest identifier; the other parts get "<ID>b", "<ID>c". Every part keeps the partition (fold / held-out)
of the merged patient; a part with documented IDH whose merged patient was excluded goes to the development fold with
the fewest patients of the same IDH status in its cohort group. No imaging result and no model output is used.
Writes splits.json (+ .sha256), patients.csv, manifest.csv, suspected_links.csv, CHANGES.md; checks: no patient in
two partitions, linked / suspected pairs never split across partitions."""
import json

import pandas as pd

from .common import FROZEN, now, out, sha256, write_md
from radiogenomics.splits import build_patients


def check(sp, man, links, sus):
    parts = {"heldout": set(sp["heldout"]), **{f"fold{k}": set(f) for k, f in enumerate(sp["folds"])}}
    names = list(parts)
    shared = [(a, b, parts[a] & parts[b]) for i, a in enumerate(names) for b in names[i + 1:] if parts[a] & parts[b]]
    where = {p: n for n, s in parts.items() for p in s}
    key2pid = dict(zip(man.cohort + ":" + man.patient_key.astype(str), man.patient_id))
    pairs = [(f"UCSF-PDGM:{r.pdgm_key}", f"UCSF-ALPTDG:{r.alptdg_key}") for r in links.itertuples()] + \
            [(r.key_a, r.key_b) for r in sus.itertuples()]
    split_pairs = [(a, b) for a, b in pairs if a in key2pid and b in key2pid and
                   where.get(key2pid[a], "x") != where.get(key2pid[b], "x")]
    return shared, split_pairs


def main():
    rej_f = out("duplicates/rejected_links.csv")
    rej = pd.read_csv(rej_f, dtype=str) if rej_f.exists() else pd.DataFrame(columns=["key_a", "key_b"])
    cur = out("split/CURRENT")
    if len(rej) == 0:
        cur.write_text(str(FROZEN) + "\n")
        write_md(out("reports/03b_split.md"), ["# 3b. Split", "", "No suspected merge rejected: the frozen split (v1) "
                 f"is used unchanged. SHA-256 {sha256(FROZEN / 'splits.json')}"])
        return
    man0 = pd.read_csv(FROZEN / "manifest.csv", dtype={"patient_key": str})
    pat0 = pd.read_csv(FROZEN / "patients.csv")
    sp0 = json.loads((FROZEN / "splits.json").read_text())
    links = pd.read_csv(FROZEN / "patient_links.csv", dtype=str)
    sus0 = pd.read_csv(FROZEN / "suspected_links.csv", dtype=str)
    drop = {frozenset((r.key_a, r.key_b)) for r in rej.itertuples()}
    sus = sus0[[frozenset((a, b)) not in drop for a, b in zip(sus0.key_a, sus0.key_b)]].reset_index(drop=True)

    old_pid = dict(zip(man0.cohort + ":" + man0.patient_key.astype(str), man0.patient_id))
    old_split = dict(zip(pat0.patient_id, pat0.split))
    man1, pat1, conflicts = build_patients(man0.drop(columns=["patient_id"]), links, sus)
    k1 = man1.cohort + ":" + man1.patient_key.astype(str)
    members = {}
    for key, p in zip(k1, man1.patient_id):
        members.setdefault(p, set()).add(key)
    by_old = {}
    for p, ks in members.items():
        olds = {old_pid[k] for k in ks}
        assert len(olds) == 1, f"a new patient spans several old patients: {ks}"   # only links were removed
        by_old.setdefault(olds.pop(), []).append((min(ks), p))
    rename = {}
    for o, lst in by_old.items():
        for i, (_, p) in enumerate(sorted(lst)):
            rename[p] = o if i == 0 else f"{o}{'bcdefgh'[i - 1]}"
    man1["patient_id"] = man1.patient_id.map(rename)
    pat1["patient_id"] = pat1.patient_id.map(rename)
    conflicts = [(rename[c[0]],) + tuple(c[1:]) for c in conflicts]

    base = lambda p: p.rstrip("bcdefgh")  # noqa: E731
    pat1["split"] = [old_split.get(base(p), "excluded") for p in pat1.patient_id]
    changes = []
    for i, r in pat1.iterrows():
        if r.subtype == -2:
            if r.split != "excluded":
                changes.append(f"{r.patient_id}: no documented IDH after the separation -> excluded (was {r.split})")
            pat1.at[i, "split"] = "excluded"
        elif r.split == "excluded":
            dev = pat1[pat1.split.str.startswith("fold") & (pat1.cohort_group == r.cohort_group)]
            same = dev[(dev.subtype == 0) == (r.subtype == 0)]
            counts = {f"fold{k}": int((same.split == f"fold{k}").sum()) for k in range(len(sp0["folds"]))}
            to = min(counts, key=lambda f: (counts[f], f))
            pat1.at[i, "split"] = to
            changes.append(f"{r.patient_id}: documented IDH after the separation -> {to} (fewest patients of the same "
                           f"IDH status in group {r.cohort_group})")
    for o, lst in by_old.items():
        if len(lst) > 1:
            ids = [rename[p] for _, p in sorted(lst)]
            keys = [sorted(members[p]) for _, p in sorted(lst)]
            changes.append(f"{o} ({old_split.get(o)}) separated into {', '.join(f'{i} {k}' for i, k in zip(ids, keys))}")

    sp1 = dict(sp0)
    sp1.update(created=now(), parent_sha256=sha256(FROZEN / "splits.json"),
               heldout=sorted(pat1[pat1.split == "heldout"].patient_id),
               folds=[sorted(pat1[pat1.split == f"fold{k}"].patient_id) for k in range(len(sp0["folds"]))],
               excluded_conflicts=[c[0] for c in conflicts],
               suspected_duplicates_merged=sus[["key_a", "key_b"]].values.tolist(),
               rejected_by_image_check=rej[["key_a", "key_b"]].values.tolist())
    d = out("split/v2")
    d.mkdir(parents=True, exist_ok=True)
    (d / "splits.json").write_text(json.dumps(sp1, indent=1))
    pat1.to_csv(d / "patients.csv", index=False)
    man1.to_csv(d / "manifest.csv", index=False)
    links.to_csv(d / "patient_links.csv", index=False)
    sus.to_csv(d / "suspected_links.csv", index=False)
    h = sha256(d / "splits.json")
    (d / "splits.json.sha256").write_text(f"{h}  splits.json\n")
    shared, split_pairs = check(sp1, man1, links, sus)
    ok = not shared and not split_pairs
    cnt = lambda p: p[p.split != "excluded"].groupby(["split", "cohort_group"]).size().rename("patients")  # noqa: E731
    diff = pd.concat([cnt(pat0).rename("v1"), cnt(pat1).rename("v2")], axis=1).fillna(0).astype(int)
    diff = diff[diff.v1 != diff.v2].reset_index()
    lines = ["# 3b. Split update after the duplicate check", "",
             f"Rejected links: {len(rej)}: " + "; ".join(f"{a} ~ {b}" for a, b in zip(rej.key_a, rej.key_b)),
             f"Split v1 SHA-256: {sp1['parent_sha256']}", f"**Split v2 SHA-256: {h}** (outputs/split/v2/splits.json)",
             "", "## Changes", ""] + [f"- {c}" for c in changes] + ["", "## Patient counts that changed", ""]
    lines += ["| split | cohort group | v1 | v2 |", "|---|---|---|---|"] + \
        [f"| {r.split} | {r.cohort_group} | {r.v1} | {r.v2} |" for r in diff.itertuples()]
    lines += ["", f"Checks: patients in two partitions: {len(shared)}; linked or suspected pairs split across "
              f"partitions: {len(split_pairs)} -> **{'OK' if ok else 'FAILED'}**"]
    write_md(d / "CHANGES.md", lines)
    write_md(out("reports/03b_split.md"), lines)
    if not ok:
        raise SystemExit("split v2 failed its checks: the frozen split stays current")
    cur.write_text(str(d) + "\n")


if __name__ == "__main__":
    main()
