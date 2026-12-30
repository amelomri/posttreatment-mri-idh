"""Mac: the A0 filesystem rule (fin.fscheck) applied to the Mac copies of what Paper 2 put on amel-filesystem (input
bundles and fetched run folders). Lists every flagged file (path / reason / SHA-256), names only; nothing is
interpreted. The investigator-reviewed list becomes ~/paper2_final_prelaunch/fs_allowed.json.
  FIN_INPUTS=~/paper2_final_bundle/inputs ~/venvs/gate12/bin/python -I prescan_fs.py <out csv> <folder> [<folder> ...]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os  # noqa: E402

import pandas as pd  # noqa: E402

from fin.fscheck import TEXT, hit, patterns  # noqa: E402
from fin.common import sha256  # noqa: E402

rx, wb = patterns()
rows = []
for root in sys.argv[2:]:
    for dp, dns, fns in os.walk(Path(root).expanduser()):
        for fn in fns:
            f = Path(dp) / fn
            why = None
            t = hit(str(f), rx, wb)
            if t:
                why = f"path contains {t}"
            elif f.suffix in TEXT and f.stat().st_size <= 200 * 2 ** 20:
                with open(f, "r", errors="ignore") as fh:
                    for line in fh:
                        t = hit(line, rx, wb)
                        if t:
                            why = f"content contains {t}"
                            break
            elif f.suffix == ".parquet":
                why = "parquet (not opened on the Mac)"
            if why:
                rows.append(dict(path=str(f), reason=why, sha256=sha256(f), size=f.stat().st_size))
R = pd.DataFrame(rows, columns=["path", "reason", "sha256", "size"])
R.to_csv(sys.argv[1], index=False)
print(f"{len(R)} flagged files")
