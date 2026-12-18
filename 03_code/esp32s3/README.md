# ESP32-S3 pilot (Gas batch 1 → 2 + CWRU load 0 → 3; head-only, TinyOL, replay; PH + ADWIN)

Design: registration §3.4, §5 and the §7 change log (`registration/registration_EN.md`). Firmware built with PlatformIO, Arduino-ESP32 core 2.0.17.

Pilot design (registration §7): Gas = energy outputs only (η reported, not a stop criterion); CWRU = combined η
(device E_u / host Δacc from `host_analysis/results/dacc_extended_cwru.csv`), stop rule 2 applies.

## Files
| Path | Role |
|---|---|
| `common/odcl_core.h` | portable C core: backbone, head, head-only / TinyOL updates, Page-Hinkley, ADWIN full-window (float32, no malloc) |
| `common/odcl_pilot.h` | session protocol (SLEEP, IDLE every K runs, warm-up, shuffled order, INFER/DETECT/ADWIN/UPDATE, ADWIN_N), timing mode |
| `dut/src/main.cpp`, `dut/platformio.ini` | DUT firmware; envs `gas`, `cwru` (energy), `gas_timing`, `cwru_timing` (block durations only) |
| `dut/odcl_model_{gas,cwru}.h` | **generated** by `tools/export_model_header.py --dataset gas|cwru` |
| `logger/src/main.cpp`, `logger/platformio.ini` | logger: INA219 mode 101 (CNVR; env `logger_timed` = timer fallback), V_bus windows, 4 marker ISRs, DUT UART |
| `tools/test_c_parity.py` | C vs Python parity: core (5 Gas seeds) + PH/ADWIN alarm streams (Gas criterion, CWRU reported) |
| `tools/dryrun_expected.py` | host dry-run of the full session -> expected accuracies + event stream per dataset |
| `tools/capture_serial.py` | save the logger stream (`pip install pyserial`) |
| `tools/calibrate_shunt.py` | 3-point INA219 calibration -> `--rshunt`, `--ioffset` |
| `tools/merge_logs.py` | merge 1..n session logs -> E per block, η (original + combined), κ vs κ*, stop rules |
| `tools/make_synthetic_log.py`, `tools/test_merge_synthetic.py` | SYNTHETIC logs with ground truth -> merge accuracy test (refused inside `05_measurements/`) |
| `tools/cost_proxy.c`, `tools/dacc_ext_main.c`, `tools/detector_parity_main.c`, `tools/parity_main.c`, `tools/host_pilot.c` | host helpers |
| `meta_template.md` | per-session metadata to copy into `05_measurements/...` |

## Wiring
```
Bench supply 5.00 V ──► INA219 VIN+ ──shunt 0.1 Ω──► VIN− ──► DUT 5V pin        (DUT USB unplugged!)
GND ─────────────────────────────────────────────── DUT GND ── logger GND ── INA219 GND
INA219 VCC/GND ──► logger 3V3/GND ;  SDA/SCL ──► logger GPIO8 / GPIO9   (I²C 400 kHz, addr 0x40)
DUT GPIO4 (INFER)  ──► logger GPIO4      DUT GPIO5 (DETECT/PH) ──► logger GPIO5
DUT GPIO6 (UPDATE) ──► logger GPIO6      DUT GPIO7 (ADWIN)     ──► logger GPIO7
DUT GPIO17 (UART1 TX, 921600) ──► logger GPIO18 (RX)
logger USB ──► host (USB-CDC)
```
GPIO35–37 are taken by the octal PSRAM of the N16R8 module and are not used.

## Procedure
1. Host: `python3 tools/test_c_parity.py && python3 tools/test_merge_synthetic.py && python3 tools/calibrate_shunt.py --selftest`.
2. Flash logger: `cd logger && pio run -e logger -t upload`.
3. Calibrate (DUT disconnected): open / 100 Ω / 47 Ω, ~10 s each with `capture_serial.py`;
   `python3 tools/calibrate_shunt.py --open o.log --load load100.log V R --load load47.log V R --out calib.json`.
4. Timing (DUT on USB, no INA219): `cd dut && pio run -e gas_timing -t upload && pio device monitor -e gas_timing`
   → copy the `FLAGS` line into `n_flags_gas` in `dut/platformio.ini`; same with `cwru_timing` → `n_flags_cwru`.
   Check the `DIAG` line (cpu 240, PM off = pm_max_mhz=0 and pm_min_mhz=0 (PM never initialised; on core 2.0.17 pm_get_config returns 0 even with CONFIG_PM_ENABLE unset — verified on the board; sdkconfig.h of qio_opi has no CONFIG_PM_ENABLE), buffers_in_psram = 0, opt = O2).
5. Flash `pio run -e gas -t upload`; rewire DUT power through the INA219, **unplug DUT USB**.
6. Per session (3 per dataset, power-cycle the DUT between sessions):
   `python3 tools/capture_serial.py <serial port> ../../05_measurements/esp32s3_sessions/gas_s<i>.log`, press EN.
   Check logger `T` lines: gap counter small (else CNVR not set in mode 101 → `logger_timed`).
7. `python3 tools/merge_logs.py --out ../../05_measurements/esp32s3_sessions/gas gas_s0.log gas_s1.log gas_s2.log --rshunt R --ioffset I`
8. Repeat 5–7 with `-e cwru`. Read `summary.md`: **STOP** if CV(E_u) > 20 % (both) or, for CWRU, combined-η CIs overlap / undefined.
9. Fill `meta.md` from `meta_template.md`.

## Known limitations
- The merge tool is tested on synthetic logs with known ground truth (3 sessions, drift, drops/dups, half-conversion offset): mean bias 0.06–0.23 %, worst 1.4 % per block type.
- PSRAM is initialised by the Arduino core (qio_opi sdkconfig) although unused: constant offset, removed by E_net.
- The logger reads on the CNVR flag in shunt-only mode; a timer-based environment (`logger_timed`) is provided as an alternative.
- Block sizes in `platformio.ini` were set from the timing and trial runs (registration §7); re-run `*_timing` if the models or the board change.
