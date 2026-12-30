#!/usr/bin/env bash
# REHEARSAL, part 2a (Mac, development stand-ins only): the unchanged remote/run_final.sh of two workers (main + helper)
# on one stand-in amel-filesystem tree, sharing one claims folder; the Mac copy is emulated (FETCHED) and the
# self-termination is a dry run. Then rehearsal_phasea_check.py: every job claimed and run exactly once, checksums,
# PHASE_A tables, A0 of both workers, filesystem check with a planted held-out token.
#   bash rehearsal_phasea.sh            (rebuilds ~/paper2_final_rehearsal/part2a from scratch)
set -uo pipefail
R="$HOME/paper2_final_rehearsal/part2a"; RUN=REH
HERE="$(cd "$(dirname "$0")" && pwd)"
chmod -R u+w "$R" 2>/dev/null; rm -rf "$R"
~/venvs/gate12/bin/python -I "$HERE/rehearsal_phasea_setup.py" --root "$R" || exit 1
FS="$R/fs"; B="$FS/paper2/final/L2"
export FIN_FS="$FS" FIN_HOME="$R/home" FIN_REHEARSAL=1 G12_REHEARSAL=1 G12_CROP=64 G12_DEVICE=cpu FIN_FAKE_MASKS=1 \
       FIN_SKIP_SETUP=1 FIN_PY="$HOME/venvs/gate12/bin/python" FIN_G0_PY="$HOME/venvs/gate0/bin/python" \
       FIN_DRY_TERMINATE=1 FIN_MAX_PROCS=2 FIN_POLL=3 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2
t0=$(date +%s)
FIN_LOCAL="$R/local_main" bash "$B/code/kit/remote/run_final.sh" "$RUN" main main > "$R/main.out" 2>&1 &
PM=$!
sleep 5
FIN_LOCAL="$R/local_w1" bash "$B/code/kit/remote/run_final.sh" "$RUN" helper w1 > "$R/w1.out" 2>&1 &
PH=$!
# emulated Mac copy: when the main instance has finished (END), copy shared PHASE_A + run folders, then FETCHED
until [[ -f "$B/runs/${RUN}_main/END" ]]; do
  sleep 10
  if ! kill -0 $PM 2>/dev/null; then break; fi
done
D="$R/mac_copy/$RUN"; mkdir -p "$D"                       # the layout of watch_final.sh
rsync -a "$B/shared_$RUN/" "$D/shared/"
rsync -a --include "${RUN}_*/***" --exclude '*' "$B/runs/" "$D/runs/"
touch "$B/runs/${RUN}_main/FETCHED"
wait $PM; RM=$?
wait $PH; RH=$?
echo "main exit $RM, helper exit $RH, $(( ($(date +%s) - t0) / 60 )) min"
rsync -a --include "${RUN}_*/***" --exclude '*' "$B/runs/" "$D/runs/"   # run folders after their final copy
~/venvs/gate12/bin/python -I "$HERE/rehearsal_phasea_check.py" --root "$R" --run "$RUN"; rc=$?
# A4 on the Mac copy (dry: DECISIONS_LOG.md untouched; a copy of it is used)
cp ~/paper2_radiogenomics/DECISIONS_LOG.md "$R/DECISIONS_LOG_copy.md"
~/venvs/gate0/bin/python -I "$HERE/a4_record.py" --run "$RUN" --results "$R/mac_copy" --log "$R/DECISIONS_LOG_copy.md" --dry \
  --inputs "$B/inputs" \
  > "$R/a4_dry.out" 2>&1 && echo "A4 dry run: OK ($R/mac_copy/$RUN/A4_RECORD.md)" || { echo "A4 dry run FAILED:"; tail -5 "$R/a4_dry.out"; rc=1; }
# implementation addendum section 3: the A4 record holds the maximum repeat difference (0 here) and the stop limit
grep -qF 'maximum |difference| 0** (stop limit 0.01' "$R/mac_copy/$RUN/A4_RECORD.md" 2>/dev/null \
  && echo "A4 record: maximum repeat difference 0 recorded (stop limit 0.01)" \
  || { echo "A4 record: maximum repeat difference line missing or not 0"; rc=1; }
exit $rc
