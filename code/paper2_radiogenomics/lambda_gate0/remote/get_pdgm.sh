#!/usr/bin/env bash
# Step 2: UCSF-PDGM v5 from TCIA (Aspera package 1065, public, CC BY 4.0) directly on the instance.
#   bash get_pdgm.sh <data folder on amel-filesystem> <state folder>
# The whole package (142 GB) goes to the instance's LOCAL disk (wiped at termination); only T1, T1c, T2, FLAIR, the
# tumour and the brain segmentation of every identifier (495 + 6 follow-up) are copied to <data>/UCSF-PDGM; the rest
# is deleted. Folders or archives are both handled. Writes <state>/PDGM_READY or <state>/PDGM_FAILED. Resumable.
set -uo pipefail
DATA="${1:?data folder}"; STATE="${2:?state folder}"
DST="$DATA/UCSF-PDGM"; DL="$HOME/pdgm_download"
KEEP='_(T1|T1c|T2|FLAIR|tumor_segmentation|brain_segmentation)\.nii\.gz$'
LINK='https://faspex.cancerimagingarchive.net/aspera/faspex?context=eyJyZXNvdXJjZSI6InBhY2thZ2VzIiwidHlwZSI6ImV4dGVybmFsX2Rvd25sb2FkX3BhY2thZ2UiLCJpZCI6IjEwNjUiLCJwYXNzY29kZSI6IjYxZmRlZDkzYzYzM2JhODIxNWYwZjBjMDU2YWRiNjk3Y2IwOTM4MDIiLCJwYWNrYWdlX2lkIjoiMTA2NSIsImVtYWlsIjoiaGVscEBjYW5jZXJpbWFnaW5nYXJjaGl2ZS5uZXQifQ=='
fail() { echo "PDGM FAILED: $*"; echo "$*" > "$STATE/PDGM_FAILED"; exit 1; }
mkdir -p "$DST" "$DL" "$STATE"
rm -f "$STATE/PDGM_FAILED"
n_kept() { find "$DST" -maxdepth 2 -name '*.nii.gz' 2>/dev/null | grep -Ec "$KEEP"; }
if [[ -f "$STATE/PDGM_READY" ]]; then echo "PDGM already on the filesystem ($(n_kept) files)"; exit 0; fi
if [[ $(n_kept) -ge 3000 ]]; then
  echo "PDGM files already on the filesystem ($(n_kept)): skipping the download"
else
  free=$(df -BG --output=avail "$HOME" | tail -1 | tr -dc 0-9)
  [[ "$free" -ge 200 ]] || fail "local disk has ${free} GB free, 200 GB needed"
  command -v unzip >/dev/null || sudo apt-get install -y -qq unzip >/dev/null
  echo "$(date '+%F %T') downloading UCSF-PDGM (142 GB) to the local disk $DL"
  ok=0
  # 1. newest aspera-cli (official Docker image): the Ruby 3.0 version 4.20 was refused by TCIA in session 1
  #    ("Access using HTTP passcode is forbidden for this endpoint", 403)
  if command -v docker >/dev/null; then
    for attempt in 1 2 3; do
      echo "docker aspera-cli (latest), attempt $attempt"
      sudo docker run --rm -v "$DL":/data docker.io/martinlaurent/ascli:latest faspex5 packages receive \
        --url="$LINK" --to-folder=/data --progress-bar=no && { ok=1; break; }
      echo "attempt $attempt failed; retrying in 60 s (resumes)"; sleep 60
    done
  else
    echo "docker not available on this instance"
  fi
  # 2. fallback: aspera-cli from Ruby gems (old version on Ubuntu 22.04)
  if [[ $ok == 0 ]]; then
    if ! command -v ascli >/dev/null; then
      echo "installing aspera-cli (gem)"
      sudo apt-get update -qq && sudo apt-get install -y -qq ruby-full >/dev/null || fail "apt-get ruby-full"
      if ruby -e 'exit(Gem::Version.new(RUBY_VERSION) >= Gem::Version.new("3.1") ? 0 : 1)'; then
        sudo gem install aspera-cli --no-document >/dev/null || fail "gem install aspera-cli"
      else
        sudo gem install aspera-cli -v 4.20.0 --no-document >/dev/null || fail "gem install aspera-cli 4.20.0"
      fi
      ascli config ascp install || fail "ascli config ascp install"
    fi
    ascli faspex5 packages receive --url="$LINK" --to-folder="$DL" --progress-bar=no && ok=1
  fi
  [[ $ok == 1 ]] || fail "download refused or failed (docker latest and gem versions); see the log"
  echo "$(date '+%F %T') download finished: $(du -sh "$DL" | cut -f1)"
  # archives in the package: extract only the needed files
  find "$DL" -type f \( -name '*.zip' -o -name '*.tar' -o -name '*.tar.gz' -o -name '*.tgz' \) | while read -r z; do
    echo "extracting the needed files from $(basename "$z")"
    case "$z" in
      *.zip) unzip -q -n "$z" '*_T1.nii.gz' '*_T1c.nii.gz' '*_T2.nii.gz' '*_FLAIR.nii.gz' '*_tumor_segmentation.nii.gz' \
               '*_brain_segmentation.nii.gz' -d "$DL/extracted" ;;
      *) mkdir -p "$DL/extracted"; tar -xf "$z" -C "$DL/extracted" --wildcards '*_T1.nii.gz' '*_T1c.nii.gz' '*_T2.nii.gz' \
               '*_FLAIR.nii.gz' '*_tumor_segmentation.nii.gz' '*_brain_segmentation.nii.gz' ;;
    esac
  done
  echo "$(date '+%F %T') copying the 6 needed files per identifier to $DST"
  find "$DL" -type d -name 'UCSF-PDGM-*_nifti' | while read -r d; do
    c=$(basename "$d"); mkdir -p "$DST/$c"
    find "$d" -maxdepth 1 -type f | grep -E "$KEEP" | while read -r f; do
      [[ -s "$DST/$c/$(basename "$f")" ]] || cp "$f" "$DST/$c/"
    done
  done
fi
nd=$(find "$DST" -maxdepth 1 -type d -name 'UCSF-PDGM-*_nifti' | wc -l); nf=$(n_kept)
echo "identifier folders: $nd (expected 501 = 495 + 6 follow-up); kept files: $nf (expected 3006)"
[[ "$nd" -ge 495 ]] || fail "only $nd identifier folders found (layout of the package? see $DL)"
sudo rm -rf "$DL"     # everything not kept is deleted (files written by docker belong to root; disk wiped anyway)
echo "$(date '+%F %T') $nd folders, $nf files" > "$STATE/PDGM_READY"
du -sh "$DST"
