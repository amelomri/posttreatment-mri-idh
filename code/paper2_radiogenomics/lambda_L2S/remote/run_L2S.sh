#!/usr/bin/env bash
# L2S ON THE INSTANCE (started detached in tmux by mac/go_L2S.sh): the 3 superseded amendment input files on
# amel-filesystem (paper2/amend/inputs) are replaced by the frozen 7 December versions; the old ones are moved to
# paper2/amend/inputs_superseded_20261207/ (read-only). Fix approved by the investigator, 11 Dec 2026, after the A0
# stop of L2 run final_20261211_1928. Only the amendment inputs folder is read; no held-out or external file.
#   1. environment: Python venv with PyYAML (for g12.lock)
#   2. before: every file recorded (SHA-256); the folder must hold exactly the 11 expected files, the 8 unchanged ones
#      equal to the Mac bundle, the 3 others the 4 December versions -> otherwise STOP with nothing changed
#   3. replace: new versions written beside and verified, old ones moved (not deleted), new ones renamed into place
#   4. verify: whole folder = Mac checksums; lock = frozen record; g12.lock --verify with the frozen amendment code
#      (kit/amend_kit + kit/project: the files hashed into the lock, the same as the final run uploads)
#   5. report: BEFORE.tsv, AFTER.tsv, L2S_REPORT.md
# Ends: the Mac copies the run folder (watch_L2S.sh writes FETCHED), the instance terminates itself (also 30 min later
# without the copy). Failure or STOP: FAILURE.md, same ending. Stuck-run guard: 60 min without progress.
#   bash run_L2S.sh <RUN_ID>
# Rehearsal only: L2S_DRY_TERMINATE=1, L2S_FS (replaces ~/amel-filesystem), L2S_VENV.
set -uo pipefail
RUN_ID="${1:?run id}"
FS="${L2S_FS:-$HOME/amel-filesystem}"
KIT="$FS/paper2/final/L1/amend_sync/kit"
R="$FS/paper2/final/L1/amend_sync/runs/$RUN_ID"
AI="$FS/paper2/amend/inputs"
SUP="$FS/paper2/amend/inputs_superseded_20261207"
VENV="${L2S_VENV:-$HOME/l2svenv}"
mkdir -p "$R/logs"
exec > >(tee -a "$R/logs/run.log") 2>&1
export PYTHONUNBUFFERED=1
# shellcheck disable=SC1091
source "$KIT/remote/common_L2S.sh"
PY="$VENV/bin/python"
SY="$KIT/remote/sync.py"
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
  { echo "# L2S FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo
    [[ -n "${2:-}" ]] && { echo "**Note:** $2"; echo; }
    echo "No held-out or external file was read. The instance terminates itself."; echo
    echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$R/logs/run.log"; echo '```'; } > "$R/FAILURE.md"
  status FAILED "$1"
  finish "failure: $1"
}

echo "$$" > "$R/run.pid"
beat
setsid bash "$KIT/remote/guard_L2S.sh" "$R" "$$" > "$R/logs/guard.log" 2>&1 < /dev/null &
say "L2S run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?}"

# ---------------------------------------------------------------- 1. environment
status "1 environment"
[[ -d "$AI" ]] || fail "amendment inputs folder missing: $AI"
( cd "$KIT" && sha256sum -c --quiet SHA256SUMS_kit ) || fail "kit files differ from SHA256SUMS_kit: nothing changed"
if [[ ! -x "$PY" ]]; then
  python3 -m venv "$VENV" || { sudo apt-get install -y -qq python3-venv && python3 -m venv "$VENV"; } || fail "Python venv"
fi
for i in 1 2 3; do
  "$VENV/bin/pip" install -q "pyyaml==6.0.2" && break
  echo "pip install failed (attempt $i); retrying in 30 s"; sleep 30
done
"$PY" -I -c "import yaml, sys; print('python', sys.version.split()[0], 'pyyaml', yaml.__version__)" || fail "PyYAML"

# ---------------------------------------------------------------- 2. before
status "2 before"
say "before: amendment inputs recorded and checked"
"$PY" -I "$SY" before "$KIT" "$AI" "$SUP" "$R"; rc=$?
case $rc in
  0) REPLACE=1 ;;
  4) REPLACE=0 ;;
  3) fail "the amendment inputs are not as expected: nothing changed (BEFORE.tsv)" ;;
  *) fail "before step (exit $rc)" ;;
esac

# ---------------------------------------------------------------- 3. replace
if [[ $REPLACE == 1 ]]; then
  status "3 replace"
  say "replace: 3 files"
  "$PY" -I "$SY" replace "$KIT" "$AI" "$SUP" "$R" || fail "replace step (see the log; BEFORE.tsv holds the state before)"
fi

# ---------------------------------------------------------------- 4. verify
status "4 verify"
say "verify: whole folder, lock record, g12.lock --verify"
"$PY" -I "$SY" verify "$KIT" "$AI" "$SUP" "$R" || fail "verification of the amendment inputs"
( cd "$KIT/amend_kit" && G12_INPUTS="$AI" G12_KIT="$KIT/amend_kit" G12_PROJECT="$KIT/project" \
    PYTHONPATH="$KIT/amend_kit" "$PY" -m g12.lock --verify ) > "$R/g12_verify.txt" 2>&1; rc=$?
cat "$R/g12_verify.txt"
[[ $rc == 0 ]] || fail "g12.lock --verify failed (g12_verify.txt)"

# ---------------------------------------------------------------- 5. report
status "5 report"
"$PY" -I "$SY" report "$KIT" "$AI" "$SUP" "$R" "$R/g12_verify.txt" || fail "report"
touch "$R/DONE"
status DONE "report: L2S_REPORT.md"
say "L2S DONE"
finish "L2S finished"
