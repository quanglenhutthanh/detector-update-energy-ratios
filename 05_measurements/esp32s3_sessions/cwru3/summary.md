# ESP32-S3 pilot — merged results (cwru, 3 sessions)

- session 0: 490177 INA219 samples, intervals > 1.5 T_conv: 856, < 0.5 T_conv: 0; V_bus 4.892 V; P_idle 189.3, 190.3, 190.9, 190.8, 191.2, 191.2, 191.2, 191.7, 191.7, 191.7, 191.7, 191.7, 191.9, 191.7, 191.7, 191.7, 191.7 mW (drift 1.3 %); P_sleep 25.1 mW; max duration mismatch 19 µs; low-SNR windows: 0
- session 1: 491360 INA219 samples, intervals > 1.5 T_conv: 848, < 0.5 T_conv: 0; V_bus 4.868 V; P_idle 188.7, 189.8, 189.8, 190.3, 190.3, 190.3, 190.8, 190.9, 190.8, 190.8, 190.8, 190.8, 190.8, 190.8, 190.8, 191.3, 190.8 mW (drift 1.3 %); P_sleep 25.0 mW; max duration mismatch 19 µs; low-SNR windows: 0
- session 2: 490701 INA219 samples, intervals > 1.5 T_conv: 878, < 0.5 T_conv: 0; V_bus 4.884 V; P_idle 189.5, 190.4, 190.4, 190.4, 190.9, 190.9, 191.4, 191.4, 191.4, 191.4, 191.4, 191.4, 191.3, 191.4, 191.6, 191.9, 191.4 mW (drift 1.3 %); P_sleep 24.8 mW; max duration mismatch 18 µs; low-SNR windows: 0
- device accuracy vs host dry-run: max |difference| 0.000 points (OK)

## Update energy (E_u, mJ per update, net idle — primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net sleep | between-session CV | ANOVA seed p | stop-1 |
|---|---|---|---|---|---|---|---|---|
| head_only | 17.3 ± 0.05 | 0.3 % | [17.27; 17.32] | 41.08 | 37.98 | 0.2 % | 8.99e-09 | False |
| replay | 34.33 ± 0.11 | 0.3 % | [34.27; 34.38] | 81.87 | 75.65 | 0.3 % | 1.14e-09 | False |
| tinyol | 1.167 ± 0.0045 | 0.4 % | [1.166; 1.169] | 2.787 | 2.576 | 0.3 % | 1.28e-05 | False |

## Energy per sample

- E_i (mJ per inference sample) = 0.05568
- E_d PH (mJ per PH step, one sample) = 5.181e-05
- E_d ADWIN (mJ per sample, full window; mean window length at check time 200) = 0.00151
- one ADWIN check: E(n) = 0.04361 + 1.831e-05·n mJ

## η (mJ per point of recovered accuracy)

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 17.85 [14.18; 20.78] | 0.9692 [0.8323; 1.218] | 16.03 [14.47; 17.53] | 1.079 [0.9863; 1.195] |
| replay | 17.48 [13.98; 20.22] | 1.963 [1.696; 2.451] | 15.95 [14.47; 17.41] | 2.152 [1.971; 2.373] |
| tinyol | 15.91 [12.72; 18.36] | 0.07338 [0.06365; 0.09117] | 14.27 [12.81; 15.71] | 0.0818 [0.07433; 0.09116] |

Sensitivity (without_seed1): head_only: original η 0.9925, combined η 1.09; replay: original η 2.022, combined η 2.174; tinyol: original η 0.0777, combined η 0.08302

## κ = E_d / E_u vs κ* (Theorem 3)

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ | triggered cheaper (n_d 0; γ 0/1) |
|---|---|---|---|---|---|
| ph/head_only | 3e-06 | 0.00322 | 0.0002901 | 0.0002565 | True / True |
| ph/replay | 1.51e-06 | 0.00162 | 0.0003714 | 0.0003393 | True / True |
| ph/tinyol | 4.44e-05 | 0.0477 | 0.0004312 | 0.0003414 | True / True |
| adwin/head_only | 8.73e-05 | 0.00331 | 0.0006871 | 0.00087 | True / True |
| adwin/replay | 4.4e-05 | 0.00167 | 0.0005385 | 0.0006232 | True / True |
| adwin/tinyol | 0.00129 | 0.049 | 0.0005089 | 0.0006205 | False / False |

## E_u(TinyOL) vs E_u(head-only) — REPLICATION, NOT a re-test of H4 (H4 was tested on the 2-strategy pilot)
Same direction as the pilot: yes. E_u,TinyOL − E_u,head-only 95 % CI [-16.1496, -16.106] mJ; ratio CI [0.0674, 0.0676] (bootstrap paired by seed).

**Stop-1 (CV E_u > 20 %)**: False · **Stop-2**: False (head-only / TinyOL pair, combined η; supplementary 3-strategy measurement — for comparison with the pilot only, not an H4 test) → **CONTINUE** (energy measurement)

## Replay vs the other two strategies (supplementary 3-strategy measurement, registration §7)

SUPPLEMENTARY 3-strategy measurement (registration §7); H4 was tested on the 2-strategy pilot and is NOT re-tested here; stop rule 2 = head_only vs tinyol

- E_u,replay / E_u,head_only = 1.985, CI 95 % [1.9834, 1.9859]; difference CI [16.9974, 17.0611] mJ
- E_u,replay / E_u,tinyol = 29.4, CI 95 % [29.3772, 29.4306]; difference CI [33.108, 33.2064] mJ
