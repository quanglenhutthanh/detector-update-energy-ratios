# Pilot — session metadata template (copy to 05_measurements/esp32s3_sessions/meta.md)

| Field | Value |
|---|---|
| Session order and duration | |
| Datasets / sessions | gas s0, s1, s2 · cwru s0, s1, s2 |
| DUT board: maker / board name | |
| DUT module | ESP32-S3-WROOM-1-N16R8 |
| USB-UART chip on the DUT board (CP2102N / CH343 / other) | |
| Power LED on the DUT board (yes/no) · RGB LED (which GPIO, switched off or not) | |
| Logger board: maker / board name | |
| INA219: module / nominal shunt value | 0.1 Ω |
| Calibration: load R measured with a meter (Ω) · V_R during the run (V) | 100 Ω: … / … · 47 Ω: … / … |
| `calibrate_shunt.py` result: rshunt_eff · ioffset · max residual | |
| Bench supply: maker/model · set voltage · voltage measured at VIN+ | 5.00 V · … |
| Room temperature at start / end (°C) | |
| DUT `DIAG` line (verbatim) | |
| Timing `FLAGS` line pasted into platformio.ini (gas / cwru) | |
| Model hash in HDR (gas `45a30fb6ece5faee`, cwru `dd640590d660e5d5`) | |
| Exclusions and data quality (power interruptions, dropped samples, …) | |
