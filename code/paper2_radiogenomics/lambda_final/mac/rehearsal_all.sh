#!/usr/bin/env bash
# FULL REHEARSAL on development data (Mac), in one go, on ONE version of the code: the kit's code SHA-256 is computed
# before and after; both must be equal (no edit during the rehearsal), and freeze_code.sh freezes only that hash.
#   part 1   rehearsal_b.py: the Phase B functions reproduce the frozen development values
#   part 2b  phase_b.py end to end on development stand-ins + independent cross-checks
#   part 2a  Phase A on the Mac: run_final.sh x 2 workers, claims, checksums, A0, gather, A4 (dry)
# Writes ~/paper2_final_rehearsal/REHEARSAL_SUMMARY.md.
#   bash ~/paper2_radiogenomics/lambda_final/mac/rehearsal_all.sh
set -uo pipefail
source "$(dirname "$0")/../config.sh"
RH=~/paper2_final_rehearsal; HERE="$KIT_LOCAL/mac"
sha() { (cd "$KIT_LOCAL" && FIN_KIT="$KIT_LOCAL" "$PY_MAC" -c "import sys; sys.path.insert(0, '.'); from fin.common import code_sha256; print(code_sha256())"); }
S0=$(sha); T0=$(date '+%F %T')
echo "code SHA-256 at the start: $S0"
"$PY_G0" -I "$HERE/rehearsal_b.py" --out "$RH/part1" > "$RH/part1.log" 2>&1; r1=$?
rm -rf "$RH/part2b"
"$PY_G0" -I "$HERE/rehearsal_phaseb_inputs.py" --out "$RH/part2b" > "$RH/part2b.log" 2>&1 \
  && "$PY_G0" -I "$HERE/phase_b.py" --rehearsal "$RH/part2b/rehearsal_inputs.json" --out "$RH/part2b/report" >> "$RH/part2b.log" 2>&1 \
  && "$PY_G0" -I "$HERE/rehearsal_phaseb_check.py" --dir "$RH/part2b" >> "$RH/part2b.log" 2>&1; r2b=$?
bash "$HERE/rehearsal_phasea.sh" > "$RH/part2a.console.log" 2>&1; r2a=$?
S1=$(sha); T1=$(date '+%F %T')
res() { [[ $1 == 0 ]] && grep -q "ALL PASSED" "$2" 2>/dev/null && echo PASS || echo FAIL; }
P1=$(res $r1 "$RH/part1/REHEARSAL_B_DEV.md"); P2B=$(res $r2b "$RH/part2b/REHEARSAL_PHASE_B.md"); P2A=$(res $r2a "$RH/part2a/REHEARSAL_PHASE_A.md")
SAME=$([[ "$S0" == "$S1" ]] && echo yes || echo "NO (edited during the rehearsal)")
ALL=$([[ $P1 == PASS && $P2B == PASS && $P2A == PASS && "$S0" == "$S1" ]] && echo "ALL PASSED" || echo "FAILED: STOP")
cat > "$RH/REHEARSAL_SUMMARY.md" <<EOF
# Full rehearsal on development data: summary

- started $T0, ended $T1
- code SHA-256 rehearsed: $S0 (end: $S1; unchanged: $SAME)
- part 1 (Phase B functions reproduce the frozen development values): $P1 (part1/REHEARSAL_B_DEV.md)
- part 2b (phase_b.py end to end, development stand-ins, cross-checks): $P2B (part2b/REHEARSAL_PHASE_B.md)
- part 2a (Phase A on the Mac, two workers, A0, claims, gather, A4 dry): $P2A (part2a/REHEARSAL_PHASE_A.md)

code_sha256_rehearsed: $S0

**$ALL**
EOF
cat "$RH/REHEARSAL_SUMMARY.md"
[[ "$ALL" == "ALL PASSED" ]]
