#!/usr/bin/env bash
# UCSF-PDGM (TCIA, CC BY 4.0) on the laptop: only T1, T1c, T2, FLAIR, tumour and brain segmentation are used (6 files
# per patient); the 142 GB package also holds DWI, SWI, HARDI/DTI, ASL and bias-corrected copies.
#   bash laptop/get_pdgm.sh list  <data folder>   FIRST: installs aspera-cli, lists the package (no download), writes
#                                                 <data folder>/downloads/UCSF-PDGM_listing.json, prints the layout
#                                                 and, if file sizes are listed, the size of the 6 needed files
#   bash laptop/get_pdgm.sh full  <data folder>   whole package (142 GB; resumes when re-run) into downloads/, then
#                                                 links the case folders into <data folder>/UCSF-PDGM
#   bash laptop/get_pdgm.sh prune <data folder>   after "full": deletes every file the project does not read
#                                                 (frees about 120 GB; keeps the 6 files per patient)
# Selective download of single files with a public Faspex link is not documented by ascli; decide after "list".
set -euo pipefail
MODE="${1:?list|full|prune}"; D="${2:-$HOME/paper2_data}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
PKG="$D/downloads/UCSF-PDGM"; mkdir -p "$PKG" "$D/UCSF-PDGM"
LINK='https://faspex.cancerimagingarchive.net/aspera/faspex?context=eyJyZXNvdXJjZSI6InBhY2thZ2VzIiwidHlwZSI6ImV4dGVybmFsX2Rvd25sb2FkX3BhY2thZ2UiLCJpZCI6IjEwNjUiLCJwYXNzY29kZSI6IjYxZmRlZDkzYzYzM2JhODIxNWYwZjBjMDU2YWRiNjk3Y2IwOTM4MDIiLCJwYWNrYWdlX2lkIjoiMTA2NSIsImVtYWlsIjoiaGVscEBjYW5jZXJpbWFnaW5nYXJjaGl2ZS5uZXQifQ=='
KEEP='_(T1|T1c|T2|FLAIR|tumor_segmentation|brain_segmentation)\.nii\.gz$'
need_ascli() {
  command -v ascli >/dev/null && return
  echo "installing aspera-cli (Ruby gem) and its transfer engine"
  sudo apt-get update -qq && sudo apt-get install -y -qq ruby-full
  if ruby -e 'exit(Gem::Version.new(RUBY_VERSION) >= Gem::Version.new("3.1") ? 0 : 1)'; then sudo gem install aspera-cli --no-document
  else sudo gem install aspera-cli -v 4.20.0 --no-document; fi
  ascli config ascp install
}
case "$MODE" in
list)
  need_ascli
  ascli faspex5 packages browse --url="$LINK" / --query.recursive=true --format=json > "$D/downloads/UCSF-PDGM_listing.json" \
    || ascli faspex5 packages browse --url="$LINK" / --format=json > "$D/downloads/UCSF-PDGM_listing.json"
  python3 - "$D/downloads/UCSF-PDGM_listing.json" "$KEEP" <<'PY'
import json, re, sys
items = json.load(open(sys.argv[1]))
items = items if isinstance(items, list) else items.get("items", items.get("data", []))
print(f"{len(items)} entries; first ones:")
for it in items[:15]:
    print("  ", {k: it.get(k) for k in ("path", "name", "type", "size") if k in it})
keep = re.compile(sys.argv[2])
sz = [(str(it.get("path") or it.get("name")), it.get("size")) for it in items]
tot = sum(s for _, s in sz if isinstance(s, (int, float)))
need = sum(s for p, s in sz if isinstance(s, (int, float)) and keep.search(p))
print(f"listed size {tot/1e9:.1f} GB; the 6 needed files per patient: {need/1e9:.1f} GB "
      f"({sum(1 for p, _ in sz if keep.search(p))} files)" if tot else
      "no sizes in this listing (folders only?): run again with a sub-folder, or use 'full' + 'prune'")
if any(str(p).endswith((".zip", ".tar", ".tar.gz", ".tgz")) for p, _ in sz):
    print("the package holds ARCHIVES: after 'full', unpack only the needed files (see laptop/README.md)")
PY
  ;;
full)
  need_ascli
  df -h "$D" | tail -1 | awk '{print "free on the data disk: " $4 " (the full package needs 142 GB)"}'
  ascli faspex5 packages receive --url="$LINK" --to-folder="$PKG" --progress-bar=no 2>&1 | tee "$D/downloads/UCSF-PDGM_download.log"
  find "$PKG" -maxdepth 5 -type d -name 'UCSF-PDGM-*_nifti' | while read -r c; do
    [[ -e "$D/UCSF-PDGM/$(basename "$c")" ]] || ln -s "$c" "$D/UCSF-PDGM/"; done
  cp -n "$HERE/data_metadata/UCSF-PDGM-metadata_v5.csv" "$D/UCSF-PDGM/"
  echo "case folders linked: $(find "$D/UCSF-PDGM" -maxdepth 1 -name 'UCSF-PDGM-*_nifti' | wc -l) (expected 501 = 495 + 6 follow-up)"
  ;;
prune)
  n_del=$(find "$PKG" -type f -name '*.nii.gz' | grep -Ev "$KEEP" | wc -l)
  echo "deleting $n_del files the project never reads (keeping T1, T1c, T2, FLAIR, tumor/brain segmentation)"
  find "$PKG" -type f -name '*.nii.gz' | grep -Ev "$KEEP" | while read -r f; do rm -f "$f"; done
  echo "kept $(find "$PKG" -type f | grep -Ec "$KEEP") files; $(du -sh "$PKG" | cut -f1) left"
  ;;
*) echo "mode: list | full | prune"; exit 1 ;;
esac
