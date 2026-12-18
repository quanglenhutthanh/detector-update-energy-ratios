# EXPLORATORY: unit energy split into time × net power (Orin Nano vs ESP32-S3)

> Exploratory analysis, done AFTER seeing the energy results of both devices (registration §7). Not used to test H1–H4 or the model check.

## gas

| block (one unit) | t ESP32 (µs) | t Orin (µs) | ESP32/Orin (time) | P_net ESP32 (mW) | P_net Orin (mW) | E ESP32 (mJ) | E Orin (mJ) | ESP32/Orin (energy) |
|---|---|---|---|---|---|---|---|---|
| infer | 1688 | 9.914 | 170.2 | 166.0 | 908.6 | 0.2801 | 0.009008 | 31.1 |
| detect | 0.4285 | 0.008583 | 49.9 | 122.1 | 529.7 | 5.231e-05 | 4.546e-06 | 11.5 |
| adwin | 14.98 | 0.06627 | 226.0 | 116.4 | 604.2 | 0.001742 | 4.004e-05 | 43.5 |
| update_head_only | 7.715e+04 | 1317 | 58.6 | 138.5 | 875.4 | 10.68 | 1.153 | 9.3 |
| update_tinyol | 5233 | 92.48 | 56.6 | 136.4 | 861.2 | 0.7139 | 0.07964 | 9.0 |
| update_replay | 1.54e+05 | 2528 | 60.9 | 137.3 | 883.4 | 21.14 | 2.233 | 9.5 |

- **E_i / E_u head-only**: ESP32 0.02622 = time 0.02188 × power 1.2; Orin 0.007814 = time 0.007528 × power 1.04; ESP32/Orin: total 3.36 = time 2.91 × power 1.15
- **E_d ADWIN / E_u TinyOL**: ESP32 0.00244 = time 0.002862 × power 0.853; Orin 0.0005027 = time 0.0007166 × power 0.702; ESP32/Orin: total 4.85 = time 3.99 × power 1.22
- **E_d PH / E_u TinyOL**: ESP32 7.328e-05 = time 8.188e-05 × power 0.895; Orin 5.708e-05 = time 9.281e-05 × power 0.615; ESP32/Orin: total 1.28 = time 0.88 × power 1.46
- **E_u TinyOL / E_u head-only**: ESP32 0.06682 = time 0.06783 × power 0.985; Orin 0.06908 = time 0.07022 × power 0.984; ESP32/Orin: total 0.97 = time 0.97 × power 1.00

## cwru

| block (one unit) | t ESP32 (µs) | t Orin (µs) | ESP32/Orin (time) | P_net ESP32 (mW) | P_net Orin (mW) | E ESP32 (mJ) | E Orin (mJ) | ESP32/Orin (energy) |
|---|---|---|---|---|---|---|---|---|
| infer | 370.8 | 6.135 | 60.4 | 150.2 | 886.9 | 0.05568 | 0.005442 | 10.2 |
| detect | 0.4269 | 0.008314 | 51.3 | 121.4 | 541.1 | 5.181e-05 | 4.498e-06 | 11.5 |
| adwin | 13.1 | 0.05867 | 223.3 | 115.3 | 608.2 | 0.00151 | 3.568e-05 | 42.3 |
| update_head_only | 1.245e+05 | 1983 | 62.8 | 138.9 | 863.0 | 17.3 | 1.712 | 10.1 |
| update_tinyol | 8483 | 142.4 | 59.6 | 137.7 | 867.8 | 1.167 | 0.1236 | 9.4 |
| update_replay | 2.49e+05 | 3977 | 62.6 | 137.9 | 867.9 | 34.33 | 3.452 | 9.9 |

- **E_i / E_u head-only**: ESP32 0.00322 = time 0.002978 × power 1.08; Orin 0.003179 = time 0.003093 × power 1.03; ESP32/Orin: total 1.01 = time 0.96 × power 1.05
- **E_d ADWIN / E_u TinyOL**: ESP32 0.001293 = time 0.001544 × power 0.838; Orin 0.0002888 = time 0.0004121 × power 0.701; ESP32/Orin: total 4.48 = time 3.75 × power 1.19
- **E_d PH / E_u TinyOL**: ESP32 4.438e-05 = time 5.032e-05 × power 0.882; Orin 3.641e-05 = time 5.839e-05 × power 0.624; ESP32/Orin: total 1.22 = time 0.86 × power 1.41
- **E_u TinyOL / E_u head-only**: ESP32 0.0675 = time 0.06813 × power 0.991; Orin 0.07219 = time 0.07179 × power 1.01; ESP32/Orin: total 0.94 = time 0.95 × power 0.99

