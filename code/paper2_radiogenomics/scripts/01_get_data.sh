#!/usr/bin/env bash
# Step 1, on the Lambda instance (run inside tmux: the PDGM download is 142 GB). Safe to re-run.
#   - clinical tables into the cohort folders
#   - UCSF-PDGM version 5 (TCIA Aspera package 1065, NIfTI, 142 GB) with IBM's aspera-cli, into
#     <data_root>/downloads/UCSF-PDGM (kept as downloaded); the case folders are then LINKED into <data_root>/UCSF-PDGM
#   - UCSF-ALPTDG: not public (data use agreement); upload it from the Mac with lambda/upload_alptdg.sh (lambda/README.md)
source "$(dirname "$0")/common.sh"
ROOT=$($PY -c "from radiogenomics.io_utils import paths; print(paths()['data_root'])")
mkdir -p "$ROOT"/{UCSF-PDGM,UCSF-ALPTDG,UCSD-PTGBM,downloads}

echo "== clinical tables"
cp data_metadata/UCSF-PDGM-metadata_v5.csv "$ROOT/UCSF-PDGM/"
cp data_metadata/UCSD_PTGBM-clinical-information_v3_2026-12-Mar.xlsx "$ROOT/UCSD-PTGBM/"   # optional cohort (E7)

echo "== UCSF-PDGM images"
PKG="$ROOT/downloads/UCSF-PDGM"
LINK='https://faspex.cancerimagingarchive.net/aspera/faspex?context=eyJyZXNvdXJjZSI6InBhY2thZ2VzIiwidHlwZSI6ImV4dGVybmFsX2Rvd25sb2FkX3BhY2thZ2UiLCJpZCI6IjEwNjUiLCJwYXNzY29kZSI6IjYxZmRlZDkzYzYzM2JhODIxNWYwZjBjMDU2YWRiNjk3Y2IwOTM4MDIiLCJwYWNrYWdlX2lkIjoiMTA2NSIsImVtYWlsIjoiaGVscEBjYW5jZXJpbWFnaW5nYXJjaGl2ZS5uZXQifQ=='
n_cases() { find "$1" -maxdepth 5 -type d -name 'UCSF-PDGM-*_nifti' 2>/dev/null | wc -l; }
if [[ $(n_cases "$PKG") -lt 495 ]]; then
  if ! command -v ascli >/dev/null; then
    echo "   installing aspera-cli (Ruby gem) and its transfer engine"
    sudo apt-get update -qq && sudo apt-get install -y -qq ruby-full
    if ruby -e 'exit(Gem::Version.new(RUBY_VERSION) >= Gem::Version.new("3.1") ? 0 : 1)'; then
      sudo gem install aspera-cli --no-document
    else
      sudo gem install aspera-cli -v 4.20.0 --no-document     # last version for Ruby < 3.1 (Ubuntu 22.04 has 3.0)
    fi
    ascli config ascp install
  fi
  mkdir -p "$PKG"
  echo "   downloading to $PKG (resumes if interrupted; log: $ROOT/downloads/UCSF-PDGM_download.log)"
  ascli faspex5 packages receive --url="$LINK" --to-folder="$PKG" --progress-bar=no 2>&1 | tee "$ROOT/downloads/UCSF-PDGM_download.log"
fi
n=$(n_cases "$PKG")
echo "   $n case folders in the download (expected 501: 495 patients + 6 follow-up scans)"
if [[ "$n" -eq 0 ]]; then
  echo "   no UCSF-PDGM-*_nifti folders found: if the package holds archives, unpack them inside $PKG and re-run"
  find "$PKG" -maxdepth 3 | head -20
  exit 1
fi
find "$PKG" -maxdepth 5 -type d -name 'UCSF-PDGM-*_nifti' | while read -r d; do
  [[ -e "$ROOT/UCSF-PDGM/$(basename "$d")" ]] || ln -s "$d" "$ROOT/UCSF-PDGM/"
done
echo "   linked: $(find "$ROOT/UCSF-PDGM" -maxdepth 1 -name 'UCSF-PDGM-*_nifti' | wc -l) case folders in $ROOT/UCSF-PDGM"

echo "== UCSF-ALPTDG: $(find "$ROOT/UCSF-ALPTDG" -mindepth 1 -maxdepth 1 -xtype d | wc -l) case folders"
echo "   (access: lambda/README.md; after upload fill the VERIFY entries of configs/cohorts.yaml)"
df -h "$ROOT/" | tail -1
