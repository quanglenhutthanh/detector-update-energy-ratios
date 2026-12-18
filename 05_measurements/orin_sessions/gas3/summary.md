# Orin Nano — per-block energy (gas, 3 official sessions)

> **Status (registration §7):** supplementary analysis, second device tier. No stopping conditions, no re-test of H1–H4, not pooled with ESP32-S3 numbers; the two devices are compared only through within-device ratios. Results are tied to the machine state during measurement.

- session 1: channel VDD_IN, 301432 reads (period 10000 µs, largest gap 29335 µs); V 4.960 V; current step 8 mA; P_idle 4944–5024 mW (mean 4977, drift 1.6 %); P_sleep 4924 mW; sensor updates per block: min 26, median 37; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- session 2: channel VDD_IN, 301459 reads (period 10000 µs, largest gap 29496 µs); V 4.960 V; current step 8 mA; P_idle 4944–5024 mW (mean 4977, drift 1.6 %); P_sleep 4924 mW; sensor updates per block: min 25, median 37; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- session 3: channel VDD_IN, 301376 reads (period 10000 µs, largest gap 24896 µs); V 4.960 V; current step 8 mA; P_idle 4944–5064 mW (mean 4991, drift 2.4 %); P_sleep 4944 mW; sensor updates per block: min 25, median 38; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- device vs host accuracy: max |difference| 0.000 points

## Update energy E_u (mJ per update; net idle = primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net (idle = mean, sensitivity) | between-session CV | quantisation uncertainty (median) | low-SNR blocks |
|---|---|---|---|---|---|---|---|---|
| head_only | 1.153 ± 0.027 | 2.4 % | [1.139; 1.164] | 7.715 | 1.128 | 1.2 % | 0.0025 | 0 of 150 |
| replay | 2.233 ± 0.072 | 3.2 % | [2.193; 2.263] | 14.83 | 2.189 | 1.4 % | 0.0051 | 0 of 150 |
| tinyol | 0.07964 ± 0.0019 | 2.4 % | [0.07895; 0.08026] | 0.5408 | 0.07791 | 1.1 % | 0.00018 | 0 of 150 |

## Energy per sample (net idle)

- E_i (mJ per inference sample) = 0.009008, CI [0.008936, 0.009067]
- E_d PH (mJ per step) = 4.546e-06, CI [4.523e-06, 4.571e-06]
- E_d ADWIN (mJ per sample; mean window at check time 233) = 4.004e-05, CI [3.283e-05, 4.494e-05]
- one ADWIN check: E(n) = 0.0007034 + 2.484e-06·n mJ

## Within-device ratios (bootstrap paired by seed)

- E_u,TinyOL / E_u,head-only: CI 95 % [0.0686, 0.0696]
- E_u,replay / E_u,head_only = 1.937, CI 95 % [1.9159, 1.9568]
- E_u,replay / E_u,tinyol = 28.04, CI 95 % [27.6458, 28.4297]

## η (mJ per point of recovered accuracy) — reported only

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 11.50 [9.12; 13.81] | 0.1003 [0.08321; 0.1269] | 9.66 [7.59; 11.93] | 0.1193 [0.0966; 0.1521] |
| replay | 10.77 [7.87; 13.37] | 0.2073 [0.1653; 0.2905] | 9.29 [7.23; 11.48] | 0.2405 [0.1947; 0.3093] |
| tinyol | 2.76 [0.65; 5.03] | 0.02882 [0.01604; 0.1183] | -4.89 [-7.89; -1.95] | undefined |

## κ = E_d / E_u (n_d = 0 primary; n_d = 1 includes E_i) and the model κ*

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ |
|---|---|---|---|---|
| ph/head_only | 3.94e-06 | 0.00782 | 0.002659 | 0.001234 |
| ph/replay | 2.04e-06 | 0.00404 | 0.001867 | 0.0004939 |
| ph/tinyol | 5.71e-05 | 0.113 | 0.002305 | 0.001401 |
| adwin/head_only | 3.47e-05 | 0.00785 | 0.0007299 | 0.0001944 |
| adwin/replay | 1.79e-05 | 0.00405 | 0.0007355 | 0.0002378 |
| adwin/tinyol | 0.000503 | 0.114 | 0.001252 | 0.00106 |

## Comparison with ESP32-S3 — within-device ratios only

| ratio | Orin Nano | ESP32-S3 |
|---|---|---|
| E_u replay / head_only | 1.937 | 1.979 |
| E_u tinyol / head_only | 0.06908 | 0.06682 |
| E_u replay / tinyol | 28.04 | 29.62 |
| E_i / E_u head_only | 0.007814 | 0.02622 |
| κ(n_d=0) ph/head_only | 3.943e-06 | 4.897e-06 |
| κ(n_d=0) ph/replay | 2.036e-06 | 2.474e-06 |
| κ(n_d=0) ph/tinyol | 5.708e-05 | 7.328e-05 |
| κ(n_d=0) adwin/head_only | 3.473e-05 | 0.0001631 |
| κ(n_d=0) adwin/replay | 1.793e-05 | 8.239e-05 |
| κ(n_d=0) adwin/tinyol | 0.0005027 | 0.00244 |

## Other channels (reported alongside, same computation)

| channel | mean P_idle (mW) | E_u net head_only | E_u net tinyol | E_u net replay | E_i net |
|---|---|---|---|---|---|
| VDD_CPU_GPU_CV | 836 | 1.131 | 0.07828 | 2.195 | 0.008842 |
| VDD_SOC | 1398 | -0.007653 | -0.0004891 | -0.0135 | -5.19e-05 |
