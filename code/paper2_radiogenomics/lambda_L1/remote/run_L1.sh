#!/usr/bin/env bash
# L1 ON THE INSTANCE (started detached in tmux by mac/go_L1.sh): download of the two UCSD-PTGBM packages (images and
# segmentations only) to amel-filesystem, then the format check. No model is run. No clinical or molecular file is
# downloaded or read on Lambda.
#   1. environment: Aspera CLI (portable package from the Mac, SHA-256 checked), Python venv with nibabel
#   2. per package: full listing BEFORE the download; any file that is not NIfTI / archive / system file stops L1
#      with nothing downloaded (names reported, never opened)
#   3. download (Aspera, resumable, 3 attempts), then the files on disk compared with the listing
#   4. archives (if any): member names checked the same way, then extracted next to the package
#   5. SHA-256 of every file (SHA256SUMS_<package>.txt; package SHA-256 = SHA-256 of that file), IDs from the names
#   6. NIfTI: header (shape, voxel size, data type, orientation, affine) + gzip integrity; segmentation files: the
#      distinct label values only (L1_LABEL_VALUES=0 skips them)
#   7. L1_REPORT.md; the packages are made read-only
# Ends: report written to amel-filesystem, the Mac copies it (watch_L1.sh writes FETCHED), the instance terminates
# itself (also 30 min after the end if the Mac does not copy). Failure or STOP: FAILURE.md, same ending. Stuck-run
# guard: 60 min without progress. No time limit.
#   bash run_L1.sh <RUN_ID>
# Environment: INSTANCE_ID; L1_LABEL_VALUES (default 1); L1_ALLOW_EXT (extra extensions allowed, e.g. ".json",
# only after the investigator saw the names); L1_NO_LISTING_OK=1 (download even if the package cannot be listed first).
# Rehearsal only: L1_DRY_TERMINATE=1, L1_FS (replaces ~/amel-filesystem).
set -uo pipefail
RUN_ID="${1:?run id}"
FS="${L1_FS:-$HOME/amel-filesystem}"
KIT="$FS/paper2/final/L1/kit"
R="$FS/paper2/final/L1/runs/$RUN_ID"
DATA="$FS/paper2/final/ucsd_ptgbm"
TOOLS="${L1_TOOLS:-$HOME/l1tools}"
VENV="${L1_VENV:-$HOME/l1venv}"
LABELS="${L1_LABEL_VALUES:-1}"
ASCLI_SHA=982de0eb74adde52b71d2f8a0e3f43d1105eabd64f3be6e818b994f0d6c91bc8
mkdir -p "$R/logs" "$DATA" "$TOOLS"
exec > >(tee -a "$R/logs/run.log") 2>&1
export PYTHONUNBUFFERED=1 L1_HEARTBEAT="$R/HEARTBEAT"
# shellcheck disable=SC1091
source "$KIT/remote/common_L1.sh"
# shellcheck disable=SC1091
source "$KIT/links.env"
PY="$VENV/bin/python"
CHK="$KIT/remote/l1_check.py"
say() { echo "===== $(date '+%F %T') $*"; }
status() { printf "phase: %s\nupdated: %s\n%s\n" "$1" "$(date '+%F %T')" "${2:-}" > "$R/STATUS"; beat; }

finish() {   # finish <reason>: END marker, wait for the Mac copy (at most 30 min), terminate
  touch "$R/END"
  wait_fetched
  terminate "$1"
  exit 0
}
fail() {     # fail <what failed> [<what to do>]
  say "FAILED: $1"
  { echo "# L1 FAILURE ($(date '+%F %T'))"; echo; echo "**What failed:** $1"; echo
    [[ -n "${2:-}" ]] && { echo "**Note:** $2"; echo; }
    echo "No file was opened beyond what the log shows. The instance terminates itself."; echo
    echo '## Last 150 lines of the run log'; echo '```'; tail -150 "$R/logs/run.log"; echo '```'; } > "$R/FAILURE.md"
  status FAILED "$1"
  finish "failure: $1"
}

echo "$$" > "$R/run.pid"
beat
setsid bash "$KIT/remote/guard_L1.sh" "$R" "$$" > "$R/logs/guard.log" 2>&1 < /dev/null &
say "L1 run $RUN_ID on $(hostname); instance ${INSTANCE_ID:-?}; label values of segmentation files: $LABELS"

# ---------------------------------------------------------------- 1. environment
status "1 environment"
ldd --version | head -1
df -h "$FS" | tail -1
avail=$(df -B1 --output=avail "$FS" | tail -1 | tr -d ' ')
[[ "$avail" =~ ^[0-9]+$ ]] && (( avail > 120000000000 )) || fail "less than 120 GB free on amel-filesystem ($avail bytes)"
TGZ="$KIT/vendor/aspera-cli-4.30.0-linux-x86_64-glibc2.28-portable.tgz"
echo "$ASCLI_SHA  $TGZ" | sha256sum -c --quiet || fail "the Aspera CLI package differs from its SHA-256"
rm -rf "$TOOLS/ascli_pkg" && mkdir -p "$TOOLS/ascli_pkg" && tar xzf "$TGZ" -C "$TOOLS/ascli_pkg" || fail "Aspera CLI extraction"
ASCLI=$(ls "$TOOLS"/ascli_pkg/*/ascli 2>/dev/null | head -1)
[[ -x "$ASCLI" ]] || fail "Aspera CLI launcher not found"
"$ASCLI" -v || fail "the Aspera CLI does not run"
asc() { "$ASCLI" --progress-bar=no --interactive=no "$@"; }
if [[ ! -x "$PY" ]]; then
  python3 -m venv "$VENV" || { sudo apt-get install -y -qq python3-venv && python3 -m venv "$VENV"; } || fail "Python venv"
fi
for i in 1 2 3; do
  "$VENV/bin/pip" install -q "numpy==1.26.4" "nibabel==5.3.2" && break
  echo "pip install failed (attempt $i); retrying in 30 s"; sleep 30
done
"$PY" -I -c "import nibabel, numpy; print('nibabel', nibabel.__version__, 'numpy', numpy.__version__)" || fail "nibabel / numpy"

# ---------------------------------------------------------------- 2-4. per package: listing, download, on-disk check
declare -A URL=([images_segmentations]="$UCSD_IMAGES_URL" [brats_gli2024_test]="$UCSD_BRATS_URL")
KEYS=(images_segmentations brats_gli2024_test)
for k in "${KEYS[@]}"; do
  DEST="$DATA/$k"
  if [[ -f "$DATA/.complete_$k" ]]; then
    say "$k: downloaded and checked by an earlier L1 run ($(cat "$DATA/.complete_$k")): download skipped"
    continue
  fi
  status "2 listing $k"
  say "$k: listing the package before any download"
  rec=1
  if ! asc faspex5 packages browse --url="${URL[$k]}" / --query=@json:'{"recursive":true}' --format=json --fields=ALL \
       > "$R/listing_$k.json" 2> "$R/logs/browse_$k.err"; then
    tail -5 "$R/logs/browse_$k.err"
    say "recursive listing failed; trying the top level"
    rec=0
    if ! asc faspex5 packages browse --url="${URL[$k]}" / --format=json --fields=ALL \
         > "$R/listing_$k.json" 2>> "$R/logs/browse_$k.err"; then
      tail -5 "$R/logs/browse_$k.err"
      if [[ "${L1_NO_LISTING_OK:-}" == 1 ]]; then
        say "no listing; L1_NO_LISTING_OK=1: download without a prior listing (files on disk checked before anything is opened)"
        rec=-1
      else
        fail "the package $k could not be listed before the download (logs/browse_$k.err); nothing downloaded" \
             "L1_NO_LISTING_OK=1 would download without a prior listing; the files on disk are then checked before anything is opened."
      fi
    fi
  fi
  if [[ $rec -ge 0 ]]; then
    "$PY" -I "$CHK" listing "$R/listing_$k.json" "$R/listing_$k.tsv" "$rec"; rc=$?
    case $rc in
      0) ;;
      3) fail "the package $k lists files that are not images or segmentations; nothing downloaded" \
              "Their names are in listing_$k.tsv (kind DISALLOWED). Labels never go to Lambda: the investigator decides." ;;
      4) fail "the content of $k could not be checked before the download (top level only, with folders, or empty); nothing downloaded" ;;
      *) fail "listing check of $k (exit $rc)" ;;
    esac
    EXP=$(awk -F'\t' 'NR > 1 && $4 != "directory" && $3 ~ /^[0-9]+$/ { s += $3 } END { printf "%.0f", s }' "$R/listing_$k.tsv")
  else
    EXP="?"
  fi

  status "3 download $k" "expected bytes: $EXP"
  mkdir -p "$DEST"
  ok=0
  for att in 1 2 3; do
    say "$k: download, attempt $att (expected bytes: $EXP)"
    asc faspex5 packages receive --url="${URL[$k]}" --to-folder="$DEST" --ts=@json:'{"resume_policy":"sparse_csum"}' \
        --format=json > "$R/logs/receive_${k}_$att.out" 2> "$R/logs/receive_${k}_$att.err" &
    apid=$!
    last=-1
    while kill -0 "$apid" 2>/dev/null; do
      sleep 60
      kb=$(du -sk "$DEST" 2>/dev/null | cut -f1)          # allocated blocks: they grow while data arrives
      [[ "$kb" != "$last" ]] && { beat; last=$kb; }
      printf "phase: 3 download %s (attempt %s)\nupdated: %s\nKB on disk: %s\nexpected bytes: %s\n" \
             "$k" "$att" "$(date '+%F %T')" "$kb" "$EXP" > "$R/STATUS"
    done
    wait "$apid"; rc=$?
    say "$k: receive exit code $rc; $(du -sh "$DEST" | cut -f1) on disk"
    tail -5 "$R/logs/receive_${k}_$att.err"
    [[ $rc == 0 ]] && { ok=1; break; }
    sleep 60
  done
  [[ $ok == 1 ]] || fail "download of $k failed 3 times (logs/receive_${k}_*.err)"

  status "3 on-disk check $k"
  LST=-; [[ $rec -ge 0 ]] && LST="$R/listing_$k.tsv"
  "$PY" -I "$CHK" ondisk "$DEST" "$LST" "$R/ondisk_$k.tsv"; rc=$?
  case $rc in
    0) ;;
    3) fail "files that are not images or segmentations are on disk in $k (left unopened; ondisk_$k.tsv)" \
            "Labels never go to Lambda: the investigator decides (the files can be deleted unopened)." ;;
    5) fail "files listed in $k are missing on disk or have another size (ondisk_$k.tsv)" ;;
    *) fail "on-disk check of $k (exit $rc)" ;;
  esac
  if grep -qP '\tarchive$' "$R/ondisk_$k.tsv"; then
    status "4 archives $k"
    "$PY" -I "$CHK" archives "$DEST" "$R" "$k" || fail "archive check or extraction of $k (archives_$k.tsv)"
  fi
  date '+%F %T' > "$DATA/.complete_$k"
  say "$k: downloaded and complete"
done

# ---------------------------------------------------------------- 5-7. SHA-256, NIfTI check, report
CK=()
for k in "${KEYS[@]}"; do
  for d in "$k" "${k}__extracted"; do
    [[ -d "$DATA/$d" ]] || continue
    status "5 SHA-256 $d"
    "$PY" -I "$CHK" manifest "$DATA/$d" "$R" "$d" || fail "SHA-256 manifest of $d"
    status "6 NIfTI check $d"
    "$PY" -I "$CHK" nifti "$DATA/$d" "$R" "$d" "$LABELS" || fail "NIfTI check of $d"
    chmod -R a-w "$DATA/$d"
    CK+=("$d")
  done
done
status "7 report"
"$PY" -I "$CHK" report "$R" "$RUN_ID" "${CK[@]}" || fail "report"
cat "$R/package_sha256.tsv"
touch "$R/DONE"
status DONE "report: L1_REPORT.md; package SHA-256: package_sha256.tsv"
say "L1 DONE"
finish "L1 finished"
