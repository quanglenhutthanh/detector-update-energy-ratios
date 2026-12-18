#!/usr/bin/env bash
# Orin — everything in one unattended run (registration §7, Orin tier: the whole procedure is fixed in advance, no
# human decision in between):  probe -> auto parameters -> per dataset: calibrate, dry + refine (max 3 dry runs)
# -> freeze block sizes -> official sessions until 3 are VALID (max 5 attempts per dataset, all kept) -> pack.
# Safe to re-run after an interruption: finished stages are skipped, sessions continue with the next number.
set -uo pipefail
cd "$(dirname "$0")"
OUT=${ODCL_OUT:?ODCL_OUT must be set}; CFG="$OUT/config"; mkdir -p "$CFG"
LOG="$OUT/RUN_ALL.log"
say() { echo "[$(date '+%F %T')] $*" | tee -a "$LOG"; }
run() { bash run.sh "$@" >> "$LOG" 2>&1; }
REST_S=${ODCL_TEST_REST_S:-120}
say "=== Orin run_all start (pid $$) FAKE=${FAKE:-0} ==="
# ---- 1. probe (once)
if ! ls -d "$OUT"/probe_* >/dev/null 2>&1; then
  say "step 1 of 4: probe"; run probe || say "probe returned an error"
fi
P=$(ls -d "$OUT"/probe_* 2>/dev/null | head -1)
if [ -z "$P" ] || [ ! -f "$P/sensor_1ms.power.csv" ]; then
  say "STOP: no power sensor data (see $LOG and $P/sysinfo.txt). Nothing measured."
  echo "FAILED_NO_SENSOR" > "$OUT/session_validity.txt"; exit 3
fi
# ---- 2. parameters by the fixed rule (once)
[ -f "$CFG/auto_params.txt" ] || python3 auto_params.py "$P/sensor_1ms" "$CFG/auto_params.txt" >> "$LOG" 2>&1
# shellcheck disable=SC1090
. "$CFG/auto_params.txt"; export PERIOD_US
say "step 2 of 4: parameters: TARGET_MS=$TARGET_MS PERIOD_US=$PERIOD_US channel=$PRIMARY_LABEL rule=$RULE"
# ---- 3. block sizes: calibrate, then dry + refine (max 3 dry runs), then freeze
for ds in gas cwru; do
  if [ ! -f "$CFG/FROZEN_$ds" ]; then
    [ -f "$CFG/flags_$ds.txt" ] || { say "step 3 of 4, $ds: calibrate"; run calibrate $ds "$TARGET_MS"; }
    for i in 1 2 3; do
      say "step 3 of 4, $ds: dry run $i"; run dry $ds
      r=$(bash run.sh refine $ds 2>&1 | tee -a "$LOG")
      echo "$r" | grep -q "flags unchanged" && break
    done
    cp "$CFG/flags_$ds.txt" "$CFG/FROZEN_$ds"; say "step 3 of 4, $ds: block sizes frozen: $(cat "$CFG/flags_$ds.txt")"
  fi
done
# ---- 4. official sessions: until 3 VALID per dataset, at most 5 attempts, every attempt kept
for ds in gas cwru; do
  valid=$(grep -l "^VALID (structure)" "$OUT"/${ds}3_orin_s*.check.txt 2>/dev/null | wc -l)
  k=$(ls "$OUT"/${ds}3_orin_s*.events.log 2>/dev/null | wc -l)
  while [ "$valid" -lt 3 ] && [ "$k" -lt 5 ]; do
    k=$((k + 1)); say "step 4 of 4, $ds: rest ${REST_S}s, then official session $k"; sleep "$REST_S"
    run session $ds $k
    if grep -q "^VALID (structure)" "$OUT/${ds}3_orin_s$k.check.txt" 2>/dev/null; then valid=$((valid + 1)); say "   session $k VALID"; else say "   session $k INVALID or interrupted (kept, not overwritten)"; fi
  done
  say "step 4 of 4, $ds: $valid valid session(s) out of $k attempt(s)"
  echo "$ds valid=$valid attempts=$k" >> "$OUT/session_validity.txt.tmp"
done
mv "$OUT/session_validity.txt.tmp" "$OUT/session_validity.txt" 2>/dev/null
say "=== finished ==="
