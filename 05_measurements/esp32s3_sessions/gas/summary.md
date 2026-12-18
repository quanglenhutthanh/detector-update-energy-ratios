# ESP32-S3 pilot — merged results (gas, 3 sessions)

- session 0: 892568 INA219 samples, intervals > 1.5 T_conv: 586, < 0.5 T_conv: 0; V_bus 4.894 V; P_idle 188.8, 190.4, 191.7, 192.4, 192.7, 192.7, 192.4, 192.7, 192.2, 192.8, 192.2, 192.7 mW (drift 2.1 %); P_sleep 25.4 mW; max duration mismatch 66 µs; low-SNR windows: 0
- session 1: 900340 INA219 samples, intervals > 1.5 T_conv: 597, < 0.5 T_conv: 0; V_bus 4.893 V; P_idle 189.0, 191.2, 191.7, 191.9, 192.2, 192.2, 193.8, 193.3, 193.3, 193.2, 193.3, 192.7 mW (drift 2.5 %); P_sleep 25.3 mW; max duration mismatch 65 µs; low-SNR windows: 0
- session 2: 894470 INA219 samples, intervals > 1.5 T_conv: 612, < 0.5 T_conv: 0; V_bus 4.892 V; P_idle 189.9, 191.7, 192.7, 192.7, 192.7, 193.2, 193.2, 193.3, 193.2, 193.2, 193.8, 193.5 mW (drift 2.0 %); P_sleep 25.8 mW; max duration mismatch 67 µs; low-SNR windows: 0
- device accuracy vs host dry-run: max |difference| 0.090 points (OK)

## Update energy (E_u, mJ per update, net idle — primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net sleep | between-session CV | ANOVA seed p | stop-1 |
|---|---|---|---|---|---|---|---|---|
| head_only | 10.78 ± 0.1 | 1.0 % | [10.69; 10.84] | 25.67 | 23.69 | 0.1 % | 2.5e-49 | False |
| tinyol | 0.7255 ± 0.0039 | 0.5 % | [0.7229; 0.7274] | 1.738 | 1.604 | 0.1 % | 1.04e-17 | False |

## Energy per sample

- E_i (mJ per inference sample) = 0.2821
- E_d PH (mJ per PH step, one sample) = 5.229e-05
- E_d ADWIN (mJ per sample, full window; mean window length at check time 233) = 0.001738
- one ADWIN check: E(n) = 0.03416 + 0.0001225·n mJ

## η (mJ per point of recovered accuracy)

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 11.50 [9.17; 13.82] | 0.9378 [0.7773; 1.186] | 9.66 [7.54; 11.88] | 1.116 [0.9061; 1.431] |
| tinyol | 2.76 [0.57; 4.94] | 0.2625 [0.1465; 1.153] | -4.89 [-8.00; -1.95] | undefined |

Secondary (original η, paired by seed): η_TinyOL/η_head-only CI [0.16200302572614023, 1.1665518064786333]; η_head − η_TinyOL CI [-0.16514309571914512, 0.8778784098222645]

Sensitivity (without_seed1): head_only: original η 1.016, combined η 1.146; tinyol: original η 0.2118, combined η —

Sensitivity (without_failed): head_only: original η 1.016, combined η 1.146; tinyol: original η 0.2118, combined η —

## κ = E_d / E_u vs κ* (Theorem 3)

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ | triggered cheaper (n_d 0; γ 0/1) |
|---|---|---|---|---|---|
| ph/head_only | 4.85e-06 | 0.0262 | 0.002659 | 0.001234 | True / True |
| ph/tinyol | 7.21e-05 | 0.389 | 0.002305 | 0.001401 | True / True |
| adwin/head_only | 0.000161 | 0.0263 | 0.0007299 | 0.0001944 | True / True |
| adwin/tinyol | 0.0024 | 0.391 | 0.001252 | 0.00106 | False / False |

## H4 part (i): E_u(TinyOL) < E_u(head-only) — **SUPPORTED**
E_u,TinyOL − E_u,head-only 95 % CI [-10.1133, -9.9657] mJ; ratio CI [0.0671, 0.0676] (bootstrap paired by seed). **Registered** test (Gas).

**Stop-1 (CV E_u > 20 %)**: False · **Stop-2**: True — **registered H4 part (ii) on Gas: NOT TESTABLE** (η_TinyOL undefined / CIs overlap; known from the host before measurement). Does not block the energy outputs (decision A). → **CONTINUE** (energy measurement)
