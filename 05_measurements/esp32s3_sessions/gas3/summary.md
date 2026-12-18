# ESP32-S3 pilot — merged results (gas, 3 sessions)

- session 0: 1318529 INA219 samples, intervals > 1.5 T_conv: 882, < 0.5 T_conv: 0; V_bus 4.894 V; P_idle 189.5, 191.2, 192.2, 192.7, 192.7, 193.3, 193.3, 193.2, 193.2, 193.2, 193.2, 193.3, 193.3, 193.2, 193.2, 193.2, 193.2 mW (drift 2.0 %); P_sleep 25.1 mW; max duration mismatch 66 µs; low-SNR windows: 0
- session 1: 1322396 INA219 samples, intervals > 1.5 T_conv: 870, < 0.5 T_conv: 0; V_bus 4.889 V; P_idle 187.7, 190.1, 191.1, 192.0, 192.5, 193.0, 193.0, 193.2, 193.6, 193.5, 193.5, 193.5, 193.5, 193.5, 193.5, 193.6, 193.2 mW (drift 3.1 %); P_sleep 24.9 mW; max duration mismatch 68 µs; low-SNR windows: 0
- session 2: 1316613 INA219 samples, intervals > 1.5 T_conv: 865, < 0.5 T_conv: 0; V_bus 4.892 V; P_idle 188.8, 191.2, 192.2, 192.8, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2, 193.2 mW (drift 2.3 %); P_sleep 24.9 mW; max duration mismatch 65 µs; low-SNR windows: 0
- device accuracy vs host dry-run: max |difference| 0.000 points (OK)

## Update energy (E_u, mJ per update, net idle — primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net sleep | between-session CV | ANOVA seed p | stop-1 |
|---|---|---|---|---|---|---|---|---|
| head_only | 10.68 ± 0.095 | 0.9 % | [10.59; 10.74] | 25.57 | 23.64 | 0.0 % | 8.33e-104 | False |
| replay | 21.14 ± 0.23 | 1.1 % | [20.91; 21.28] | 50.83 | 46.98 | 0.0 % | 5.93e-86 | False |
| tinyol | 0.7139 ± 0.003 | 0.4 % | [0.7117; 0.7155] | 1.723 | 1.592 | 0.0 % | 2.74e-24 | False |

## Energy per sample

- E_i (mJ per inference sample) = 0.2801
- E_d PH (mJ per PH step, one sample) = 5.231e-05
- E_d ADWIN (mJ per sample, full window; mean window length at check time 233) = 0.001742
- one ADWIN check: E(n) = 0.0341 + 0.0001223·n mJ

## η (mJ per point of recovered accuracy)

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 11.50 [9.12; 13.81] | 0.9292 [0.7705; 1.176] | 9.66 [7.59; 11.93] | 1.106 [0.8957; 1.409] |
| replay | 10.77 [7.87; 13.37] | 1.963 [1.572; 2.741] | 9.29 [7.23; 11.48] | 2.277 [1.842; 2.926] |
| tinyol | 2.76 [0.65; 5.03] | 0.2583 [0.1433; 1.063] | -4.89 [-7.89; -1.95] | undefined |

Sensitivity (without_seed1): head_only: original η 1.007, combined η 1.136; replay: original η 2.156, combined η 2.34; tinyol: original η 0.2083, combined η —

Sensitivity (without_failed): head_only: original η 1.007, combined η 1.136; replay: original η 2.156, combined η 2.34; tinyol: original η 0.2083, combined η —

## κ = E_d / E_u vs κ* (Theorem 3)

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ | triggered cheaper (n_d 0; γ 0/1) |
|---|---|---|---|---|---|
| ph/head_only | 4.9e-06 | 0.0262 | 0.002659 | 0.001234 | True / True |
| ph/replay | 2.47e-06 | 0.0133 | 0.001867 | 0.0004939 | True / True |
| ph/tinyol | 7.33e-05 | 0.392 | 0.002305 | 0.001401 | True / True |
| adwin/head_only | 0.000163 | 0.0264 | 0.0007299 | 0.0001944 | True / True |
| adwin/replay | 8.24e-05 | 0.0133 | 0.0007355 | 0.0002378 | True / True |
| adwin/tinyol | 0.00244 | 0.395 | 0.001252 | 0.00106 | False / False |

## E_u(TinyOL) vs E_u(head-only) — REPLICATION, NOT a re-test of H4 (H4 was tested on the 2-strategy pilot)
Same direction as the pilot: yes. E_u,TinyOL − E_u,head-only 95 % CI [-10.028, -9.8781] mJ; ratio CI [0.0666, 0.0672] (bootstrap paired by seed).

**Stop-1 (CV E_u > 20 %)**: False · **Stop-2**: True (head-only / TinyOL pair, combined η; supplementary 3-strategy measurement — for comparison with the pilot only, not an H4 test) → **CONTINUE** (energy measurement)

## Replay vs the other two strategies (supplementary 3-strategy measurement, registration §7)

SUPPLEMENTARY 3-strategy measurement (registration §7); H4 was tested on the 2-strategy pilot and is NOT re-tested here; stop rule 2 = head_only vs tinyol

- E_u,replay / E_u,head_only = 1.979, CI 95 % [1.974, 1.9837]; difference CI [10.3202, 10.549] mJ
- E_u,replay / E_u,tinyol = 29.62, CI 95 % [29.3805, 29.7711]; difference CI [20.2019, 20.5638] mJ
