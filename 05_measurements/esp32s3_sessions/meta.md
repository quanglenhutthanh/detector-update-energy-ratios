# ESP32-S3 pilot — session metadata (fields of `03_code/esp32s3/meta_template.md`)

Raw logger streams are not included in this package; the session names below identify the sessions in `summary.json` (`sessions[].log`).

## Two-strategy sessions (`gas/`, `cwru/`)

| Field | Value |
|---|---|
| Session order | Gas s1, s2, s3, then CWRU s1, s2, s3. Gas sessions ≈ 9–13 min each, CWRU sessions ≈ 3–5 min each |
| Datasets / sessions | gas: `gas_s1.log`, `gas_s2.log`, `gas_s3.log` · cwru: `cwru_s1.log`, `cwru_s2.log`, `cwru_s3.log`. Every session starts cold (DUT unpowered ≥ 10 s) |
| DUT board | generic ESP32-S3 development board (black PCB, two USB-C ports); programmed through its USB-UART bridge port |
| DUT module | labelled `ESP32-S3-N16R8` (WROOM-1 not stated); ESP32-S3 rev v0.2; 16 MB quad flash (mfr `0x68`, dev `0x4018`); 8 MB PSRAM — **differs from the registered module; declared in registration §7** |
| USB-UART chip on the DUT board | not identified |
| Power LED · RGB LED on the DUT board | power LED: present, lit when powered (included in P_idle). RGB LED: present, not driven by the firmware; on/off state not recorded |
| Logger board | `ESP32-S3 DEV KIT` (green PCB) on an expansion base; module `ESP32-S3-WROOM-1-N16R8`; read through the native USB port |
| INA219: module / nominal shunt | green breakout module with screw terminals; 0.1 Ω |
| Calibration | done before the sessions, **without a multimeter** (declared in §7): open circuit (V 4.9563 V) · 1 × 220 Ω nominal (V_R 4.9171 V) · 2 × 220 Ω in parallel (V_R 4.8760 V); V_R measured by the logger; resistor tolerance 5 % |
| `calibrate_shunt.py` result | rshunt_eff 0.101589 Ω · ioffset +0.1119 mA · max residual 0.080 mA (`esp32s3_calibration/calib.json`) |
| Supply | `5V` pin of an Arduino Uno powered over USB (declared in §7). At the DUT `5Vin`: ≈ 4.89 V in IDLE, ≈ 4.83–4.85 V while running (source resistance ≈ 1.81 Ω) |
| Room temperature at start / end (°C) | **not recorded** |
| DUT `DIAG` line | `cpu_mhz=240, psram_found=0, spiram_total=8388607, pm_get_config=0, pm_max_mhz=0, pm_min_mhz=0, buffers_in_psram=0, opt=O2, wifi=off, bt=off, markers=4/5/6/7` (internal_free 316 xxx in the timing build; 310 724 in the `cwru` session build) |
| `FLAGS` in `platformio.ini` | gas: N_I 1, N_D 233, N_A 11, N_U_head 2, N_U_TinyOL 22, AN_WORK 91512 · cwru: N_I 1, N_D 244, N_A 10, N_U_head 1, N_U_TinyOL 13, AN_WORK 263940 (rule "shortest block ≥ 110 ms", §7) |
| Model hash in HDR | gas `45a30fb6ece5faee` · cwru `dd640590d660e5d5` (match) |
| Firmware | gas: 8 KB loopTask stack (unchanged) · cwru: adds `SET_LOOP_TASK_STACK_SIZE(16 * 1024)` (declared in §7) |
| Analysis | `merge_logs.py` after three log-reading fixes (declared in §7), `--rshunt 0.101589 --ioffset 1.119162e-04`; results `gas/`, `cwru/`; supply-sag sensitivity: `sensitivity_vbus_sag.md` |
| Registration version in force at the end of these sessions | `registration_v03.md` (SHA-256 `04b8f0f38908ae8043365f9ad94a0c410e4b6ed634f09238fcc01e1c7803ed05`) |
| Exclusions and data quality | (1) One Gas run was excluded on the session-validity criterion (start of the stream missing; registration §7). (2) Trial sessions run before the official sessions are not used for analysis. (3) A burst of marker noise at DUT power-up in `gas_s3` and `cwru_s3` (before `SYNC`) is dropped when reading. (4) Missed samples 0.06–0.18 % per session; 0 marker ring-buffer overflows within sessions. |

## Three-strategy sessions (`gas3/`, `cwru3/`) — same circuit, same two boards, same calibration

| Field | Value |
|---|---|
| Session order | after the two-strategy sessions: Gas `gas3_s1.log`, `gas3_s2.log`, `gas3_s3.log`, then CWRU `cwru3_s1.log`, `cwru3_s2.log`, `cwru3_s3.log` |
| Duration / number of lines | Gas 779 / 781 / 778 s, 1 329 749 / 1 333 615 / 1 327 829 lines · CWRU 294 s each, 500 916 / 502 109 / 506 474 lines |
| DUT firmware | env `gas3`, `cwru3` (= two-strategy build + `-DODCL_WITH_REPLAY -DODCL_N_U_REPLAY=1`; 16 KB loopTask for both); built with PlatformIO (gas3 image 1 663 104 bytes) |
| `FLAGS` | as above + `N_U_replay = 1` (shortest replay block: Gas 152.0 ms, CWRU 249.0 ms; shortest block of the session 110.36 / 110.14 ms) |
| Model hash · buffer hash in HDR/HDR3 | gas `45a30fb6ece5faee` · buf `da28e412431eb37f` — cwru `dd640590d660e5d5` · buf `0b0017f5f5f42a45` |
| Start | cold, DUT unpowered ≥ 10 s before every session; logger reset with `esptool chip_id` (session `gas3_s1`) and `esptool --no-stub chip_id` (all later sessions) |
| Trial sessions (not analysed) | one full trial session per dataset |
| Room temperature | **not recorded** |
| Analysis | `merge_logs.py` (detects three strategies automatically; re-running it on the two-strategy sessions reproduced their results byte for byte), `--rshunt 0.101589 --ioffset 1.119162e-04`; results `gas3/`, `cwru3/`; supply-sag sensitivity: second part of `sensitivity_vbus_sag.md` |
| Registration version in force during these sessions | `registration_v05.md` (SHA-256 `86193aa2527c637aa3342de7814960bc6bcaca0dce1852590bf031c1bb974428`) |
| Exclusions and data quality | (1) `cwru3_s2`: 14 noisy marker edges before HDR; `cwru3_s3`: 5039 noisy edges plus a logger marker-buffer overflow at t ≈ 5 s, before the DUT started (HDR at 9.6 s); full match after SYNC. No session excluded. (2) Not pooled with the six two-strategy sessions (different firmware binary). |
