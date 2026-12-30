#!/usr/bin/env bash
# CHECKPOINT BACKUP (you run this yourself; prepared 12 Dec 2026 at the investigator's request). Copies the 81
# checkpoints of the final evaluation (75 deep fold models best.pt, the five nnU-Net folds, the independent nnU-Net)
# from amel-filesystem to this Mac (~/paper2_checkpoint_backup/files/<same path>) and checks every copy against its
# frozen SHA-256 (final lock d66d4cd5...). On amel-filesystem only those 81 files are read; nothing is written there;
# no held-out or external file is opened. One instance of the cheapest type with capacity in us-east-1 (any type).
#   bash ~/paper2_radiogenomics/lambda_backup/mac/go_backup.sh
# Options (environment): ITYPE_WANT=<type> (instead of the cheapest type); MAX_PRICE=<$/h> (default 10).
# Steps: Mac checks (kit checksums; manifest = frozen records; files already verified on the Mac are skipped; free
# space) -> NO instance running on your Lambda account -> cheapest type with capacity in us-east-1 -> you type yes
# (billing starts) -> launch with amel-filesystem -> stuck guard on the instance (it terminates itself after 30 min
# without contact from this Mac) -> the 81 files hashed ON the instance (read only) -> each pending file copied and
# checked on the Mac -> all 81 re-checked on the Mac -> report -> this script terminates the instance and confirms it.
# Any failure or Ctrl-C after the launch terminates the instance.
set -uo pipefail
caffeinate -i -w $$ >/dev/null 2>&1 &                       # the Mac does not sleep while this script runs
source "$(dirname "$0")/../config.sh"
[[ -f ~/.lambda_env ]] || { echo "~/.lambda_env (K=...) missing"; exit 1; }
api() { "$PY_MAC" "$API_PY" "$@"; }
say() { echo "$(date '+%T') $*"; }
M="$KIT_LOCAL/manifest.tsv"
F="$BACKUP/files"
rows() { tail -n +2 "$M"; }                                  # path sha256 bytes kind
macsha() { shasum -a 256 "$1" 2>/dev/null | cut -c1-64; }

# ---------------------------------------------------------------- 1. Mac checks (no Lambda)
( cd "$KIT_LOCAL" && shasum -a 256 -c --quiet SHA256SUMS_kit ) || { echo "kit files differ from SHA256SUMS_kit: launch refused"; exit 1; }
"$PY_MAC" -I "$KIT_LOCAL/mac/make_manifest.py" --check "$M" || { echo "launch refused"; exit 1; }
[[ -f "$SSH_KEY" ]] || { echo "SSH key $SSH_KEY missing"; exit 1; }
say "checking the copies already on the Mac"
PENDING=(); need=0
while IFS=$'\t' read -r p h b _; do
  [[ -f "$F/$p" && "$(macsha "$F/$p")" == "$h" ]] && continue
  PENDING+=("$p"); [[ "$b" == - ]] && b=500000000; need=$((need + b))   # nnU-Net checkpoints: size unknown, 0.5 GB assumed
done < <(rows)
if [[ ${#PENDING[@]} == 0 ]]; then
  say "all 81 checkpoints are already on the Mac and match their frozen SHA-256: nothing to launch"; exit 0
fi
free_kb=$(df -Pk "$BACKUP" | awk 'NR == 2 {print $4}')
(( free_kb >= MIN_FREE_GB * 1048576 && free_kb * 1024 >= need + 2000000000 )) \
  || { echo "only $((free_kb / 1048576)) GB free on the Mac (need about $(( (need + 2000000000) / 1000000000 )) GB, at least $MIN_FREE_GB GB): launch refused"; exit 1; }
say "Mac checks passed: kit checksums, manifest = frozen records, ${#PENDING[@]} of 81 files to copy (about $((need / 1000000)) MB), $((free_kb / 1048576)) GB free"

# ---------------------------------------------------------------- 2. nothing running; instance type and price
running=$(api instances 2>&1) || { echo "Lambda API not reachable: nothing launched"; exit 1; }
if [[ -n "$running" ]]; then
  echo "instances already on your Lambda account:"; echo "$running"
  echo "nothing launched (the backup starts only when no instance is running)"; exit 1
fi
say "no instance running on your Lambda account"
if [[ -n "${ITYPE_WANT:-}" ]]; then read -r ITYPE PRICE < <(api available "$ITYPE_WANT"); else read -r ITYPE PRICE < <(api cheapest_any); fi
[[ "$ITYPE" != none ]] || { echo "no capacity in us-east-1 right now (${ITYPE_WANT:-any type}): nothing launched; try later"; exit 1; }
python3 -c "import sys; sys.exit(0 if $PRICE <= $MAX_PRICE else 1)" || { echo "$ITYPE costs \$$PRICE/h (more than \$$MAX_PRICE): nothing launched (MAX_PRICE=<\$/h> to allow)"; exit 1; }
RUN_ID="BK_$(date +%Y%m%d_%H%M)"
R="$RUNS_LOCAL/$RUN_ID"
echo
echo "This launches $ITYPE (\$$PRICE/h) in us-east-1 with amel-filesystem. Billing starts now."
echo "Run $RUN_ID: the 81 checkpoints are hashed on the instance (read only) and the ${#PENDING[@]} not yet on this Mac are"
echo "copied to $F and checked against their frozen SHA-256. Nothing is written on amel-filesystem; no held-out"
echo "or external file is opened. This script terminates the instance at the end or on any failure; if this Mac stops,"
echo "the instance terminates itself after 30 min. Estimate: 15-60 min (depends on your internet speed)."
read -r -p "Type yes to launch: " ok
[[ "$ok" == yes ]] || { echo "cancelled"; exit 0; }
mkdir -p "$R"
exec > >(trap '' INT TERM HUP; exec tee -a "$R/go.log") 2>&1   # the log survives Ctrl-C, so the termination is shown

# ---------------------------------------------------------------- 3. launch
LAUNCH_EPOCH=$(date +%s)
IID=$(api launch "$ITYPE" "paper2-backup")
[[ "$IID" != FAILED* && -n "$IID" ]] || { echo "launch failed: $IID"; exit 1; }
printf "INSTANCE_ID=%s\nRUN_ID=%s\nLAUNCH_EPOCH=%s\nPRICE=%s\nITYPE=%s\n" "$IID" "$RUN_ID" "$LAUNCH_EPOCH" "$PRICE" "$ITYPE" > "$SESSION_FILE"
KA=""
terminate_confirmed() {
  [[ -n "$KA" ]] && kill "$KA" 2>/dev/null
  say "terminating $IID"
  local r st i
  for i in 1 2 3; do r=$(api terminate "$IID"); [[ "$r" == terminated ]] && break; say "  terminate: $r (retrying)"; sleep 20; done
  for i in $(seq 1 30); do
    read -r st _ < <(api instance "$IID")
    [[ "$st" == terminated || "$st" == gone ]] && { say "instance $IID: $st"; echo "STATE=$st" >> "$SESSION_FILE"; return 0; }
    sleep 10
  done
  say "WARNING: instance $IID still '$st' after 5 min: run check_instances.sh and stop_backup.sh"
  return 1
}
abort() {
  trap - INT TERM HUP; trap '' PIPE                         # a closed terminal must not stop the termination
  say "FAILED after the launch: $1"
  echo "FAILED: $1" > "$R/FAILED"
  terminate_confirmed
  exit 1
}
trap 'abort "interrupted"' INT TERM HUP
say "launched $IID; waiting until it is active (2-10 min)"
IP=""
for i in $(seq 1 60); do
  read -r st ip _ fs < <(api instance "$IID")
  say "  status=$st ip=$ip"
  if [[ "$st" == active && "$ip" != - ]]; then IP=$ip; break; fi
  [[ "$st" == terminated || "$st" == gone ]] && abort "instance $st while booting"
  sleep 15
done
[[ -n "$IP" ]] || abort "not active after 15 min"
[[ "$fs" == *amel-filesystem* ]] || abort "amel-filesystem not attached"
echo "IP=$IP" >> "$SESSION_FILE"
SSH="ssh $SSH_OPTS ubuntu@$IP"
ok=0
for i in $(seq 1 60); do
  if $SSH true 2>/dev/null; then ok=$((ok + 1)); [[ $ok -ge 3 ]] && break; sleep 5; else ok=0; sleep 10; fi
done
[[ $ok -ge 3 ]] || abort "SSH not stable after about 10 min"
say "SSH ready"
rs() {   # ssh with retries on connection failures only (exit 255)
  local rc t
  for t in 1 2 3 4 5 6; do
    $SSH "$@"; rc=$?
    [[ $rc != 255 ]] && return $rc
    say "  SSH connection failed (attempt $t of 6); retrying in 20 s"; sleep 20
  done
  return 255
}
rr() {   # copy with retries
  local t
  for t in 1 2 3 4; do "$@" && return 0; say "  copy failed (attempt $t of 4); retrying in 20 s"; sleep 20; done
  return 1
}

# ---------------------------------------------------------------- 4. guard, then hash the 81 files on the instance
rs "mkdir -p ~/$REMOTE_WORK && test -d ~/$REMOTE_FS/paper2" || abort "amel-filesystem/paper2 not found on the instance"
rr scp $SSH_OPTS -q "$M" "$KIT_LOCAL/remote/check_BK.sh" "$KIT_LOCAL/remote/guard_BK.sh" "ubuntu@$IP:$REMOTE_WORK/" || abort "upload of the manifest and scripts"
rr scp $SSH_OPTS -q ~/.lambda_env "ubuntu@$IP:.lambda_env" && rs "chmod 600 ~/.lambda_env" || abort "API key copy"
rs "touch ~/$REMOTE_WORK/ALIVE && INSTANCE_ID=$IID setsid nohup bash ~/$REMOTE_WORK/guard_BK.sh ~/$REMOTE_WORK > ~/$REMOTE_WORK/guard.log 2>&1 < /dev/null &" \
  || abort "could not start the guard"
sleep 3
rs "pgrep -f '[g]uard_BK.sh' >/dev/null" || abort "the guard is not running"
( while kill -0 $$ 2>/dev/null; do $SSH "touch ~/$REMOTE_WORK/ALIVE" 2>/dev/null; sleep 300; done ) &
KA=$!
say "guard running on the instance (terminates it after 30 min without contact from this Mac)"
say "hashing the 81 checkpoints on amel-filesystem (read only; a few minutes)"
rs "bash ~/$REMOTE_WORK/check_BK.sh ~/$REMOTE_WORK/manifest.tsv ~/$REMOTE_WORK/REMOTE.tsv" || abort "hashing on the instance failed"
rr scp $SSH_OPTS -q "ubuntu@$IP:$REMOTE_WORK/REMOTE.tsv" "$R/REMOTE.tsv" || abort "copy of REMOTE.tsv"
n_rok=$(awk -F'\t' 'NR > 1 && $5 == "yes"' "$R/REMOTE.tsv" | wc -l | tr -d ' ')
say "on amel-filesystem: $n_rok of 81 checkpoints match their frozen SHA-256"
rok() { awk -F'\t' -v p="$1" 'NR > 1 && $1 == p && $5 == "yes" {print $4}' "$R/REMOTE.tsv"; }

# ---------------------------------------------------------------- 5. copy the pending files, each checked on the Mac
need=0
for p in "${PENDING[@]}"; do b=$(rok "$p"); [[ -n "$b" ]] && need=$((need + b)); done
free_kb=$(df -Pk "$BACKUP" | awk 'NR == 2 {print $4}')
(( free_kb * 1024 >= need + 2000000000 )) || abort "not enough space on the Mac: $((need / 1000000)) MB to copy, $((free_kb / 1024)) MB free"
say "copying $((need / 1000000)) MB"
[[ -d "$F" ]] && find "$F" -type d -exec chmod u+w {} +
i=0; COPY_FAIL=()
for p in "${PENDING[@]}"; do
  i=$((i + 1))
  h=$(awk -F'\t' -v p="$p" 'NR > 1 && $1 == p {print $2}' "$M")
  b=$(rok "$p")
  if [[ -z "$b" ]]; then say "[$i/${#PENDING[@]}] NOT COPIED (does not match on amel-filesystem): $p"; COPY_FAIL+=("$p"); continue; fi
  d="$F/$p"; mkdir -p "$(dirname "$d")"
  done_ok=0
  for t in 1 2; do
    rm -f "$d.part"
    rr scp $SSH_OPTS -q "ubuntu@$IP:$REMOTE_FS/$p" "$d.part" || continue
    if [[ "$(macsha "$d.part")" == "$h" ]]; then
      chmod u+w "$d" 2>/dev/null; mv -f "$d.part" "$d" && chmod 444 "$d" && done_ok=1 && break
    fi
    say "  SHA-256 differs after the copy (attempt $t of 2): $p"
  done
  rm -f "$d.part"
  if [[ $done_ok == 1 ]]; then say "[$i/${#PENDING[@]}] ok $((b / 1000000)) MB $p"; else say "[$i/${#PENDING[@]}] FAILED $p"; COPY_FAIL+=("$p"); fi
done

# ---------------------------------------------------------------- 6. all 81 re-checked on the Mac; report
say "re-checking all 81 copies on the Mac"
printf "path\tsha256_frozen\tsha256_mac\tbytes\tok\tkind\n" > "$R/VERIFY.tsv"
n_ok=0; tot=0
while IFS=$'\t' read -r p h _ k; do
  g=$(macsha "$F/$p"); g=${g:-missing}; b=$(stat -f %z "$F/$p" 2>/dev/null || echo -)
  ok=no; [[ "$g" == "$h" ]] && { ok=yes; n_ok=$((n_ok + 1)); tot=$((tot + b)); }
  printf "%s\t%s\t%s\t%s\t%s\t%s\n" "$p" "$h" "$g" "$b" "$ok" "$k" >> "$R/VERIFY.tsv"
done < <(rows)
find "$F" -type f -exec chmod 444 {} + ; find "$F" -type d -exec chmod 555 {} +
END_EPOCH=$(date +%s)
hours=$(python3 -c "print(round(($END_EPOCH - $LAUNCH_EPOCH) / 3600, 2))")
RESULT=PASS; [[ $n_ok == 81 && $n_rok == 81 ]] || RESULT=INCOMPLETE
{
  echo "# Checkpoint backup $RUN_ID: **$RESULT**"
  echo
  echo "- Instance $IID ($ITYPE, \$$PRICE/h, us-east-1, amel-filesystem attached); launched $(date -r "$LAUNCH_EPOCH" '+%F %T %Z')."
  echo "- On amel-filesystem (hashed on the instance, read only): **$n_rok of 81** checkpoints match their frozen SHA-256."
  echo "- On this Mac ($F): **$n_ok of 81** copies match their frozen SHA-256 ($((tot / 1000000)) MB); files read-only (444), folders 555."
  echo "- Copied in this run: $(( ${#PENDING[@]} - ${#COPY_FAIL[@]} )) of ${#PENDING[@]} pending files; not copied: ${#COPY_FAIL[@]}."
  echo "- Frozen records: final lock d66d4cd5... -> SHA256SUMS_inputs 480abd0b... -> models_final.json (75 deep fold models) and nnunet_sha256.json (5 folds + independent)."
  echo "- Manifest SHA-256 $(macsha "$M"); REMOTE.tsv $(macsha "$R/REMOTE.tsv"); VERIFY.tsv $(macsha "$R/VERIFY.tsv")."
  echo "- Nothing was written on amel-filesystem; no held-out or external file was opened."
  echo "- About $hours h of instance time until this report, about \$$(python3 -c "print(round($hours * $PRICE, 2))")."
  if [[ $RESULT != PASS ]]; then
    echo; echo "## Not matching (send to the investigator; do not re-run without asking)"; echo
    awk -F'\t' 'NR > 1 && $5 != "yes" {print "- amel-filesystem: " $1 " (found " $3 ")"}' "$R/REMOTE.tsv"
    awk -F'\t' 'NR > 1 && $5 != "yes" {print "- Mac: " $1 " (found " $3 ")"}' "$R/VERIFY.tsv"
  fi
} > "$R/BACKUP_REPORT.md"

# ---------------------------------------------------------------- 7. terminate and confirm
trap - INT TERM HUP
rs "touch ~/$REMOTE_WORK/DONE" 2>/dev/null
terminate_confirmed; tc=$?
echo "- Instance terminated: $([[ $tc == 0 ]] && echo "confirmed $(date '+%F %T %Z')" || echo "NOT CONFIRMED: run check_instances.sh")." >> "$R/BACKUP_REPORT.md"
chmod -R a-w "$R"
echo
cat "$R/BACKUP_REPORT.md"
echo
echo "Report: $R/BACKUP_REPORT.md"
[[ $RESULT == PASS ]] || exit 3
