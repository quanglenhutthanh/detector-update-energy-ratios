# ESP32-S3 pilot — merged results (cwru, 3 sessions)

- session 0: 338850 INA219 samples, intervals > 1.5 T_conv: 585, < 0.5 T_conv: 0; V_bus 4.895 V; P_idle 189.3, 190.4, 190.9, 190.9, 191.9, 193.2, 191.9, 191.7, 191.7, 191.9, 192.3, 192.4 mW (drift 2.0 %); P_sleep 25.1 mW; max duration mismatch 20 µs; low-SNR windows: 0
- session 1: 340602 INA219 samples, intervals > 1.5 T_conv: 576, < 0.5 T_conv: 0; V_bus 4.896 V; P_idle 190.4, 190.9, 191.4, 191.4, 191.9, 191.9, 191.9, 191.9, 192.4, 192.4, 192.4, 192.4 mW (drift 1.0 %); P_sleep 25.1 mW; max duration mismatch 20 µs; low-SNR windows: 0
- session 2: 339463 INA219 samples, intervals > 1.5 T_conv: 613, < 0.5 T_conv: 0; V_bus 4.896 V; P_idle 190.4, 190.9, 191.3, 191.9, 191.9, 191.9, 192.3, 192.4, 192.4, 192.4, 192.4, 192.4 mW (drift 1.0 %); P_sleep 25.1 mW; max duration mismatch 20 µs; low-SNR windows: 0
- device accuracy vs host dry-run: max |difference| 0.000 points (OK)

## Update energy (E_u, mJ per update, net idle — primary metric)

| strategy | mean ± SD | CV | 95 % CI | gross | net sleep | between-session CV | ANOVA seed p | stop-1 |
|---|---|---|---|---|---|---|---|---|
| head_only | 17.68 ± 0.071 | 0.4 % | [17.66; 17.71] | 41.68 | 38.53 | 0.1 % | 0.000259 | False |
| tinyol | 1.166 ± 0.0035 | 0.3 % | [1.164; 1.168] | 2.791 | 2.578 | 0.0 % | 3.38e-13 | False |

## Energy per sample

- E_i (mJ per inference sample) = 0.05588
- E_d PH (mJ per PH step, one sample) = 5.163e-05
- E_d ADWIN (mJ per sample, full window; mean window length at check time 200) = 0.001511
- one ADWIN check: E(n) = 0.04339 + 1.825e-05·n mJ

## η (mJ per point of recovered accuracy)

| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |
|---|---|---|---|---|
| head_only | 17.85 [14.18; 20.79] | 0.991 [0.8501; 1.246] | 16.03 [14.52; 17.53] | 1.103 [1.009; 1.218] |
| tinyol | 15.91 [12.74; 18.36] | 0.07331 [0.06364; 0.09088] | 14.27 [12.78; 15.69] | 0.08173 [0.07437; 0.09128] |

Secondary (original η, paired by seed): η_TinyOL/η_head-only CI [0.06849151219134415, 0.0795761043543063]; η_head − η_TinyOL CI [0.7842006781417346, 1.1549427211664465]

Sensitivity (without_seed1): head_only: original η 1.015, combined η 1.114; tinyol: original η 0.07762, combined η 0.08294

## κ = E_d / E_u vs κ* (Theorem 3)

| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ | triggered cheaper (n_d 0; γ 0/1) |
|---|---|---|---|---|---|
| ph/head_only | 2.92e-06 | 0.00316 | 0.0002901 | 0.0002565 | True / True |
| ph/tinyol | 4.43e-05 | 0.048 | 0.0004312 | 0.0003414 | True / True |
| adwin/head_only | 8.55e-05 | 0.00325 | 0.0006871 | 0.00087 | True / True |
| adwin/tinyol | 0.0013 | 0.0492 | 0.0005089 | 0.0006205 | False / False |

## H4 part (i): E_u(TinyOL) < E_u(head-only) — **SUPPORTED**
E_u,TinyOL − E_u,head-only 95 % CI [-16.5414, -16.4939] mJ; ratio CI [0.0659, 0.066] (bootstrap paired by seed). CWRU: **supplementary analysis**, not a registered test.

**Stop-1 (CV E_u > 20 %)**: False · **Stop-2**: False — combined CWRU η: CIs overlap / undefined. **CWRU is a supplementary analysis after the deviation, declared before measurement — not the registered H4 test.** → **CONTINUE** (energy measurement)
