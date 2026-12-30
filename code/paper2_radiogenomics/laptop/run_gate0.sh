#!/usr/bin/env bash
# Gate 0 on the laptop (CPU, expert masks), in stages that STOP for review. laptop/README.md explains each stage.
#   STAGE=data   bash laptop/run_gate0.sh   manifest (step 2) + BraTS matching and duplicate audit with images (step 3a)
#                                           -> review work/audit/duplicate_candidates.csv, then:
#   STAGE=split  bash laptop/run_gate0.sh   split ONCE (frozen), split audit, provenance, DATA CHECKS
#                                           -> send work/audit/data_checks.md; fill PREREGISTRATION.md (date, SHA-256)
#   STAGE=gate0 GATE0_APPROVED=yes bash laptop/run_gate0.sh
#                                           only after the supervisor's OK: expert-only cache (step 5), features (step
#                                           6), classical models + Gate 0 report (step 7) -> work/tables/phase1_gate0.md
#   STAGE=export bash laptop/run_gate0.sh   work/ results (no images, no cache) -> paper2_gate0_<date>.tar.gz for the
#                                           Mac / Lambda (the frozen split is reused there unchanged)
# Data: PAPER2_DATA_ROOT (default ~/paper2_data) with UCSF-PDGM/ and UCSF-ALPTDG/. JOBS: parallel processes
# (default: min(cores, RAM in GB / 2)). Nothing here uses the GPU or the network, and nothing touches Lambda.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
export PAPER2_DATA_ROOT="${PAPER2_DATA_ROOT:-$HOME/paper2_data}"
export FS=/nonexistent                       # no Lambda filesystem here: BraTS matching uses the CV-pool volumes
if [[ -z "${JOBS:-}" ]]; then
  ram=$(awk '/MemTotal/ {print int($2 / 1048576)}' /proc/meminfo 2>/dev/null || echo 16)
  cores=$(nproc 2>/dev/null || sysctl -n hw.ncpu)
  JOBS=$(( cores < ram / 2 ? cores : ram / 2 )); (( JOBS >= 1 )) || JOBS=1
fi
export JOBS
source scripts/common.sh
W=$($PY -c "from radiogenomics.io_utils import paths; import os; print(os.path.dirname(paths()['work']['manifest']))")
log() { mkdir -p "$W/logs"; echo "$W/logs/laptop_$1_$(date +%Y%m%d_%H%M).log"; }
echo "data: $PAPER2_DATA_ROOT | work: $W | Python: $PY | JOBS=$JOBS"

case "${STAGE:-}" in
data)
  for c in UCSF-PDGM UCSF-ALPTDG; do
    [[ -d "$PAPER2_DATA_ROOT/$c" ]] || { echo "missing $PAPER2_DATA_ROOT/$c (laptop/README.md, part 2)"; exit 1; }
  done
  [[ -f "$PAPER2_DATA_ROOT/UCSF-PDGM/UCSF-PDGM-metadata_v5.csv" ]] || cp data_metadata/UCSF-PDGM-metadata_v5.csv "$PAPER2_DATA_ROOT/UCSF-PDGM/"
  L=$(log data)
  { bash scripts/02_manifest.sh && bash scripts/03_splits.sh; } 2>&1 | tee "$L"
  echo
  echo "expected: UCSF-PDGM 495 scans / 495 patients; UCSF-ALPTDG 596 scans / 298 patients; 62 links."
  echo "REVIEW work/audit/duplicate_candidates.csv (verdict 'different lesion position' = not merged), then:"
  echo "  STAGE=split bash laptop/run_gate0.sh"
  ;;
split)
  L=$(log split)
  STAGE=split bash scripts/03_splits.sh 2>&1 | tee "$L"
  echo
  echo "DATA CHECKS: $W/audit/data_checks.md (send it; the proposal is updated from it)."
  echo "Fill PREREGISTRATION.md now: date, SHA-256 of work/splits.json (printed above), counts. Gate 0 waits for the OK:"
  echo "  STAGE=gate0 GATE0_APPROVED=yes bash laptop/run_gate0.sh"
  ;;
gate0)
  [[ "${GATE0_APPROVED:-}" == "yes" ]] || { echo "Gate 0 starts only after the data checks are approved: GATE0_APPROVED=yes"; exit 1; }
  H=$( (sha256sum "$W/splits.json" 2>/dev/null || shasum -a 256 "$W/splits.json") | cut -d' ' -f1)
  grep -q "SHA-256 of splits.json: $H" "${PAPER2_PREREG:-PREREGISTRATION.md}" || {
    echo "PREREGISTRATION.md does not hold the SHA-256 of work/splits.json ($H): fill it in (and the date) first"; exit 1; }
  L=$(log gate0)
  { EXPERT_ONLY=1 bash scripts/05_preprocess.sh && MASKS=expert bash scripts/06_features.sh \
      && PAR="${PAR:-$(( JOBS > 1 ? JOBS / 2 : 1 ))}" CLASSICAL_THREADS="${CLASSICAL_THREADS:-2}" bash scripts/07_classical.sh; } 2>&1 | tee "$L"
  echo
  echo "GATE 0 DONE: $W/tables/phase1_gate0.md (verdict at the top). STOP: decide before any Lambda session."
  ;;
export)
  OUT="${EXPORT_DIR:-$HOME}/paper2_gate0_$(date +%Y%m%d).tar.gz"
  tar -czf "$OUT" -C "$(dirname "$W")" \
    --exclude 'work/cache/*.npz' --exclude 'work/masks' --exclude 'work/nnunet_inputs' --exclude 'work/runs' \
    "$(basename "$W")" PREREGISTRATION.md
  echo "$OUT ($(du -h "$OUT" | cut -f1)): manifest, links, patients, frozen split, audits, data checks, features, CV"
  echo "predictions, Gate 0 tables, checksums. No images, no cache. Copy it to the Mac (scp / encrypted drive)."
  ;;
*) echo "STAGE=data | split | gate0 | export (laptop/README.md)"; exit 1 ;;
esac
