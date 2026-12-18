#!/usr/bin/env bash
# Orin Nano runner. Usage (from this folder):
#   ./run.sh probe                 system info + sensor probe + timing (10 min, no result used for the paper)
#   ./run.sh calibrate <gas|cwru> [target_ms]   first block sizes from timing (default target 1000 ms)
#   ./run.sh dry <gas|cwru>        one full session, NOT for analysis; then:  ./run.sh refine <gas|cwru>
#   ./run.sh refine <gas|cwru>     enlarge block sizes so that the shortest block of the dry session >= target
#   ./run.sh session <gas|cwru> <k>   official session number k (block-size flags must not change)
#   ./run.sh pack                  out/ -> one .tar.gz archive of the results
# Options (environment): PERIOD_US=5000 sampler period · FAKE=1 synthetic sensor (off-device tests ONLY)
set -euo pipefail
cd "$(dirname "$0")"
OUT=${ODCL_OUT:-out}                      # ODCL_OUT is set by the caller of run_all.sh (-> <root>/output)
FL=${ODCL_OUT:+$ODCL_OUT/config}; FL=${FL:-.}   # block-size flags live next to the results so that they come back too
mkdir -p "$OUT" "$FL" build; export ODCL_FLAGS_DIR="$FL"
PERIOD_US=${PERIOD_US:-5000}
FAKE_ARG=""; [ "${FAKE:-0}" = "1" ] && FAKE_ARG="--fake"
PY=python3

dsflags() { case "$1" in
  gas) echo "" ;;
  cwru) echo "-DODCL_DATASET_CWRU -DODCL_D_IN=64 -DODCL_C=10" ;;
  *) echo "dataset must be gas or cwru" >&2; exit 2 ;; esac; }

build() { # build <ds> <timing|session>
  local ds=$1 mode=$2 extra=""
  if [ "$mode" = timing ]; then extra="-DODCL_TIMING_ONLY"; else
    [ -f "$FL/flags_$ds.txt" ] || { echo "flags_$ds.txt missing: run: bash run.sh calibrate $ds <TARGET_MS>" >&2; exit 2; }
    extra="$(cat "$FL/flags_$ds.txt")"; fi
  # shellcheck disable=SC2046,SC2086
  gcc -O2 -std=gnu11 -ffp-contract=off -pthread -DODCL_WITH_REPLAY -DODCL_N_REPS=10 -DODCL_K_IDLE=10 -DODCL_ORDER_SEED=0x013528FFu \
      $(dsflags "$ds") $extra -o "build/${ds}_${mode}" orin_session.c -lm
}

sysinfo() {
  { echo "== date"; date -Is
    echo "== uname"; uname -a
    echo "== nv_tegra_release"; cat /etc/nv_tegra_release 2>&1 || true
    echo "== jetpack"; dpkg -l 2>/dev/null | grep -i -E "nvidia-jetpack|nvidia-l4t-core" || true
    echo "== model"; tr -d '\0' < /proc/device-tree/model 2>/dev/null || true; echo
    echo "== nvpmodel"; (nvpmodel -q 2>&1 || sudo -n nvpmodel -q 2>&1 || echo "nvpmodel needs sudo: run 'sudo nvpmodel -q' and note the result") | head -5
    echo "== nvpmodel status file"; cat /var/lib/nvpmodel/status 2>&1 || true
    echo "== jetson_clocks"; (systemctl is-active jetson_clocks 2>&1 || true); ls /sys/devices/system/cpu/cpu0/cpufreq/ >/dev/null 2>&1 && echo "cpu0 min/max: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_min_freq 2>/dev/null) / $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq 2>/dev/null)"
    echo "== cpus online"; cat /sys/devices/system/cpu/online 2>&1 || true
    echo "== governors"; for c in /sys/devices/system/cpu/cpu[0-9]*; do echo "$c $(cat $c/cpufreq/scaling_governor 2>/dev/null) $(cat $c/cpufreq/scaling_cur_freq 2>/dev/null)"; done
    echo "== root fs"; df -h / | tail -1
    echo "== gcc"; gcc --version | head -1
    echo "== python"; $PY --version
    echo "== hwmon"; for d in /sys/class/hwmon/hwmon*; do echo "$d name=$(cat $d/name 2>/dev/null) update_interval=$(cat $d/update_interval 2>/dev/null) samples=$(cat $d/samples 2>/dev/null)"; for l in $d/in*_label; do [ -f "$l" ] && echo "   $(basename $l)=$(cat $l) in=$(cat ${l%_label}_input 2>/dev/null)mV"; done; done
    echo "== thermal"; for z in /sys/class/thermal/thermal_zone*; do echo "$(cat $z/type 2>/dev/null) $(cat $z/temp 2>/dev/null)"; done
    echo "== sha256 of sources"; sha256sum orin_session.c run.sh ../esp32s3/common/*.h ../esp32s3/dut/odcl_model_*.h ../esp32s3/dut/odcl_buf_*.h 2>&1
  } > "$1" 2>&1
}

timing3() { # timing3 <ds> -> build/timing_<ds>_{1,2,3}.txt
  build "$1" timing
  for i in 1 2 3; do "./build/$1_timing" > "build/timing_$1_$i.txt"; done
}

cmd=${1:-}; ds=${2:-}
case "$cmd" in
  probe)
    P="$OUT/probe_$(date +%Y%m%d_%H%M%S)"; mkdir -p "$P"
    sysinfo "$P/sysinfo.txt"
    for d in gas cwru; do timing3 $d; cp build/timing_${d}_*.txt "$P/"; done
    gcc -O2 -std=gnu11 -ffp-contract=off -pthread -DODCL_WITH_REPLAY -o build/probe orin_session.c -lm
    ./build/probe --out "$P/sensor_1ms" --period-us 1000 --probe 10 $FAKE_ARG || echo "sensor probe failed (see message above)" | tee "$P/sensor_FAILED.txt"
    [ -f "$P/sensor_1ms.power.csv" ] && $PY probe_summary.py "$P/sensor_1ms" | tee "$P/sensor_summary.txt"
    echo; echo "DONE. Results in $P (archive the output folder with: bash run.sh pack)." ;;
  calibrate)
    [ -f "$FL/flags_$ds.txt" ] && [ "${FORCE:-0}" != 1 ] && { echo "flags_$ds.txt already exists (use refine, or FORCE=1 to redo)"; exit 2; }
    timing3 "$ds"
    $PY flags_tool.py from-timing "$ds" "${3:-1000}" build/timing_${ds}_1.txt build/timing_${ds}_2.txt build/timing_${ds}_3.txt
    cat "$FL/flags_$ds.txt" ;;
  refine)
    $PY flags_tool.py from-dry "$ds" "$OUT/${ds}3_orin_dry.events.log"
    cat "$FL/flags_$ds.txt" ;;
  dry|session)
    if [ "$cmd" = dry ]; then name="${ds}3_orin_dry"; else k=${3:?session number}; name="${ds}3_orin_s$k"; fi
    if [ -e "$OUT/$name.events.log" ]; then
      if [ "$cmd" = dry ]; then
        ts=$(date +%H%M%S)
        for ext in events.log power.csv meta.txt sysinfo.txt check.txt; do [ -e "$OUT/$name.$ext" ] && mv "$OUT/$name.$ext" "$OUT/$name.old_$ts.$ext"; done
      else
        echo "$OUT/$name.events.log exists — official sessions are never overwritten (use the next session number)"; exit 2
      fi
    fi
    build "$ds" session
    sysinfo "$OUT/$name.sysinfo.txt"
    { echo "flags: $(cat "$FL/flags_$ds.txt")"; echo "target_ms: $(cat "$FL/flags_$ds.target" 2>/dev/null)"; echo "period_us: $PERIOD_US"; echo "fake: ${FAKE:-0}"
      echo "binary sha256: $(sha256sum build/${ds}_session | cut -d' ' -f1)"; echo "start: $(date -Is)"; } > "$OUT/$name.meta.txt"
    echo "running $name ... do not touch the machine (no SSH typing, no other programs) until it prints DONE"
    "./build/${ds}_session" --out "$OUT/$name" --period-us "$PERIOD_US" $FAKE_ARG
    echo "end: $(date -Is)" >> "$OUT/$name.meta.txt"
    $PY check_orin_session.py "$OUT/$name" "$ds" | tee "$OUT/$name.check.txt"
    echo "DONE $name" ;;
  pack)
    f="$(cd "$OUT/.." && pwd)/ODCL_Orin_output_$(date +%Y%m%d_%H%M%S).tar.gz"
    tar czf "$f" -C "$(cd "$OUT/.." && pwd)" "$(basename "$OUT")"
    echo "created $f" ;;
  *) sed -n 2,11p "$0"; exit 2 ;;
esac
