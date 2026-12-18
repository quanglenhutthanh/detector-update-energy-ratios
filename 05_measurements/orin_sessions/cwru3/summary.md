# Orin Nano — per-block energy (cwru, 3 official sessions)

> **Status (registration §7):** supplementary analysis, second device tier. No stopping conditions, no re-test of H1–H4, not pooled with ESP32-S3 numbers; the two devices are compared only through within-device ratios. Results are tied to the machine state during measurement.

- session 1: channel VDD_IN, 296443 reads (period 10000 µs, largest gap 26244 µs); V 4.960 V; current step 8 mA; P_idle 4944–5024 mW (mean 4976, drift 1.6 %); P_sleep 4924 mW; sensor updates per block: min 25, median 36; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- session 2: channel VDD_IN, 296499 reads (period 10000 µs, largest gap 30413 µs); V 4.960 V; current step 8 mA; P_idle 4944–5024 mW (mean 4999, drift 1.6 %); P_sleep 4964 mW; sensor updates per block: min 23, median 36; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- session 3: channel VDD_IN, 296418 reads (period 10000 µs, largest gap 26880 µs); V 4.960 V; current step 8 mA; P_idle 4944–5040 mW (mean 4977, drift 1.9 %); P_sleep 4924 mW; sensor updates per block: min 26, median 36; low-SNR blocks (P_block − P_idle < 10 steps): 0 of 642
- device vs host accuracy: max |difference| 0.000 points

## Update energy E_u (mJ per update; net idle = primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net (idle = mean, sensitivity) | between-session CV | quantisation uncertainty (median) | low-SNR blocks |
|---|---|---|---|---|---|---|---|---|
| head_only | 1.712 ± 0.033 | 1.9 % | [1.702; 1.721] | 11.6 | 1.671 | 0.6 % | 0.004 | 0 of 150 |
| replay | 3.452 ± 0.075 | 2.2 % | [3.436; 3.467] | 23.28 | 3.374 | 0.2 % | 0.0079 | 0 of 150 |
| tinyol | 0.1236 ± 0.0026 | 2.1 % | [0.1231; 0.124] | 0.8337 | 0.1207 | 0.3 % | 0.00028 | 0 of 150 |

## Energy per sample (net idle)

- E_i (mJ per inference sample) = 0.005442, CI [0.005398, 0.00548]
- E_d PH (mJ per step) = 4.498e-06, CI [4.462e-06, 4.532e-06]
- E_d ADWIN (mJ per sample; mean window at check time 200) = 3.568e-05, CI [3.26e-05, 3.798e-05]
- one ADWIN check: E(n) = 0.0009121 + 4.076e-07·n mJ

## Within-device ratios (bootstrap paired by seed)

- E_u,TinyOL / E_u,head-only: CI 95 % [0.0717, 0.0727]
- E_u,replay / E_u,head_only = 2.017, CI 95 % [2.0016, 2.0329]
- E_u,replay / E_u,tinyol = 27.94, CI 95 % [27.7884, 28.0807]

## η (mJ per point of recovered accuracy) — reported only

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 17.85 [14.18; 20.78] | 0.09591 [0.08259; 0.1203] | 16.03 [14.47; 17.53] | 0.1067 [0.09758; 0.1183] |
| replay | 17.48 [13.98; 20.22] | 0.1974 [0.1704; 0.247] | 15.95 [14.47; 17.41] | 0.2163 [0.1983; 0.2385] |
| tinyol | 15.91 [12.72; 18.36] | 0.007766 [0.006727; 0.009681] | 14.27 [12.81; 15.71] | 0.008658 [0.007864; 0.009654] |

## κ = E_d / E_u (n_d = 0 primary; n_d = 1 includes E_i) and the model κ*

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ |
|---|---|---|---|---|
| ph/head_only | 2.63e-06 | 0.00318 | 0.0002901 | 0.0002565 |
| ph/replay | 1.3e-06 | 0.00158 | 0.0003714 | 0.0003393 |
| ph/tinyol | 3.64e-05 | 0.0441 | 0.0004312 | 0.0003414 |
| adwin/head_only | 2.08e-05 | 0.0032 | 0.0006871 | 0.00087 |
| adwin/replay | 1.03e-05 | 0.00159 | 0.0005385 | 0.0006232 |
| adwin/tinyol | 0.000289 | 0.0443 | 0.0005089 | 0.0006205 |

## Comparison with ESP32-S3 — within-device ratios only

| ratio | Orin Nano | ESP32-S3 |
|---|---|---|
| E_u replay / head_only | 2.017 | 1.985 |
| E_u tinyol / head_only | 0.07219 | 0.0675 |
| E_u replay / tinyol | 27.94 | 29.4 |
| E_i / E_u head_only | 0.003179 | 0.00322 |
| κ(n_d=0) ph/head_only | 2.628e-06 | 2.996e-06 |
| κ(n_d=0) ph/replay | 1.303e-06 | 1.509e-06 |
| κ(n_d=0) ph/tinyol | 3.641e-05 | 4.438e-05 |
| κ(n_d=0) adwin/head_only | 2.085e-05 | 8.731e-05 |
| κ(n_d=0) adwin/replay | 1.034e-05 | 4.399e-05 |
| κ(n_d=0) adwin/tinyol | 0.0002888 | 0.001293 |

## Other channels (reported alongside, same computation)

| channel | mean P_idle (mW) | E_u net head_only | E_u net tinyol | E_u net replay | E_i net |
|---|---|---|---|---|---|
| VDD_CPU_GPU_CV | 835 | 1.676 | 0.1208 | 3.378 | 0.005319 |
| VDD_SOC | 1408 | -0.01327 | -0.0008914 | -0.02423 | -3.801e-05 |
