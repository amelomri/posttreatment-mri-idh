#!/usr/bin/env bash
# L1R ON THE INSTANCE (started detached in tmux by mac/go_L1R.sh): lossless re-orientation of the UCSD-PTGBM inputs
# to LPS voxel order (option 1 approved by the investigator, 11 Dec 2026). Images and expert masks only: no label, no
# model, nothing else. The originals (L1 packages) stay untouched and read-only.
#   1. environment: Python venv with nibabel 5.3.2, numpy 1.26.4 (as L1 and the Gate 0 record)
#   2. UCSF-ALPTDG development files: headers only -> their voxel order (must be one order: LPS)
#   3. copies: 890 files (178 first examinations x t1n, t1c, t2w, t2f, expert mask) -> <UCSD root>/lps/<scan_id>/,
#      each verified (source SHA-256 = L1 manifest; positions and voxel values identical; LPS; header codes kept)
#   4. final: sources and copies hashed again, copies made read-only, REORIENT_REPORT.md
# Ends: report written to amel-filesystem, the Mac copies it (watch_L1R.sh writes FETCHED), the instance terminates
# itself (also 30 min after the end if the Mac does not copy). Failure or STOP: FAILURE.md, same ending. Stuck-run
# guard: 60 min without progress. No time limit.
#   bash run_L1R.sh <RUN_ID>
# Environment: INSTANCE_ID; L1R_REPLACE=1 (only after the investigator decided: remove an incomplete lps/ folder of an
# earlier failed L1R run before copying). Rehearsal only: L1R_DRY_TERMINATE=1, L1R_FS (replaces ~/amel-filesystem).
set -uo pipefail
RUN_ID="${1:?run id}"
FS="${L1R_FS:-$HOME/amel-filesystem}"
KIT="$FS/paper2/final/L1/reorient/kit"
R="$FS/paper2/final/L1/reorient/runs/$RUN_ID"
UCSD="$FS/paper2/final/ucsd_ptgbm"
DEVDATA="$FS/paper2/gate0/data"
VENV="${L1R_VENV:-$HOME/l1rvenv}"
mkdir -p "$R/logs"
exec > >(tee -a "$R/logs/run.log") 2>&1
export PYTHONUNBUFFERED=1 L1R_HEARTBEAT="$R/HEARTBEAT"
# shellcheck disable=SC1091
source "$KIT/remote/common_L1R.sh"
PY="$VENV/bin/python"
RO="$KIT/remote/reorient.py"
say() { echo "===== $(date '+%F %T') $*"; }
status() { printf "phase: %s\nupdated: %s\n%s\n" "$1" "$(date '+%F %T')" "${2:-}" > "$R/STATUS"; beat; }

finish() {   # finish <reason>: END marker, wait for the Mac copy (at most 30 min), terminate
  touch "$R/END"
  wait_fetched
  terminate "$1"
  exit 0
}
fail() {     # fail <what failed> [<note>]
  say "FAILED: $1"
  { echo "# L1R FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo
    [[ -n "${2:-}" ]] && { echo "**Note:** $2"; echo; }
    echo "The originals were only read. The instance terminates itself."; echo
    echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$R/logs/run.log"; echo '```'; } > "$R/FAILURE.md"
  status FAILED "$1"
  finish "failure: $1"
}

echo "$$" > "$R/run.pid"
beat
setsid bash "$KIT/remote/guard_L1R.sh" "$R" "$$" > "$R/logs/guard.log" 2>&1 < /dev/null &
say "L1R run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?}"

# ---------------------------------------------------------------- 1. environment and inputs
status "1 environment"
NP=$(nproc); NP=$(( NP > 16 ? 16 : NP )); (( NP >= 1 )) || NP=1
echo "CPUs: $(nproc) (using $NP processes)"
for d in "$UCSD/images_segmentations" "$UCSD/brats_gli2024_test" "$DEVDATA/UCSF-ALPTDG"; do
  [[ -d "$d" ]] || fail "folder missing on amel-filesystem: $d"
done
for k in images_segmentations brats_gli2024_test; do
  [[ -f "$UCSD/.complete_$k" ]] || fail "L1 did not mark $k complete ($UCSD/.complete_$k missing)"
done
if [[ ! -x "$PY" ]]; then
  python3 -m venv "$VENV" || { sudo apt-get install -y -qq python3-venv && python3 -m venv "$VENV"; } || fail "Python venv"
fi
for i in 1 2 3; do
  "$VENV/bin/pip" install -q "numpy==1.26.4" "nibabel==5.3.2" "pandas==2.2.3" && break
  echo "pip install failed (attempt $i); retrying in 30 s"; sleep 30
done
"$PY" -I -c "import nibabel, numpy, pandas; print('nibabel', nibabel.__version__, 'numpy', numpy.__version__, 'pandas', pandas.__version__)" \
  || fail "nibabel / numpy / pandas"
"$PY" -I -c "import nibabel, numpy; assert nibabel.__version__ == '5.3.2' and numpy.__version__ == '1.26.4'" || fail "wrong nibabel / numpy version"
if [[ -e "$UCSD/lps" ]]; then
  if [[ "${L1R_REPLACE:-}" == 1 ]]; then
    say "L1R_REPLACE=1: removing the earlier lps/ folder (copies only; the originals are not touched)"
    chmod -R u+w "$UCSD/lps" && rm -rf "$UCSD/lps" || fail "could not remove the earlier lps/ folder"
  elif [[ -n "$(find "$UCSD/lps" -type f | head -1)" ]]; then
    fail "lps/ already holds files (an earlier L1R run): nothing copied" \
         "The investigator decides; L1R_REPLACE=1 removes the earlier copies (the originals are never touched)."
  fi
fi

# ---------------------------------------------------------------- 2. development voxel order (headers only)
status "2 UCSF-ALPTDG development headers"
say "UCSF-ALPTDG development files: headers only"
"$PY" -I "$RO" dev "$KIT/lists/alptdg_dev_files.tsv" "$DEVDATA" "$R"; rc=$?
case $rc in
  0) ;;
  3) fail "the UCSF-ALPTDG development files are not all in LPS voxel order: nothing copied" \
          "ALPTDG_DEV_HEADERS.tsv lists them. The target voxel order needs the investigator's decision." ;;
  *) fail "development header check (exit $rc)" ;;
esac

# ---------------------------------------------------------------- 3. copies
status "3 copies" "890 files"
say "copies: 890 files with $NP processes"
"$PY" -I "$RO" copy "$KIT/lists/reorient_list.tsv" "$UCSD" "$R" "$NP"; rc=$?
case $rc in
  0) ;;
  3) fail "at least one copy could not be written or verified (REORIENT_RECORD.tsv, column error)" ;;
  *) fail "copy step (exit $rc)" ;;
esac

# ---------------------------------------------------------------- 4. final checks and report
status "4 final checks"
say "final checks: sources and copies hashed again; copies made read-only"
"$PY" -I "$RO" final "$KIT/lists/reorient_list.tsv" "$UCSD" "$R"; rc=$?
[[ $rc == 0 ]] || fail "final checks (REORIENT_REPORT.md)"
touch "$R/DONE"
status DONE "report: REORIENT_REPORT.md; record: REORIENT_RECORD.tsv"
say "L1R DONE"
finish "L1R finished"
