# ESP32-S3 pilot — sensitivity analysis: supply (V_bus) sag with load (supplementary, declared in registration §7)

**Status:** reported ALONGSIDE the primary result, never instead of it. The primary result (`gas/summary.md`, `cwru/summary.md`) uses V_bus measured in IDLE and interpolated.
**Correction model:** V(I) = V_IDLE,interpolated(t) − R_source · (I(t) − I_IDLE(t)), I_IDLE = median current right after each V_bus window (inside the IDLE block).
**R_source = 1.812 Ω** — linear fit of V_bus(VIN−) against current over the three official calibration points (`esp32s3_calibration/`), largest residual 0.71 mV. Includes the internal resistance of the Arduino supply, the wiring and the shunt.
**Tool:** `03_code/esp32s3/tools/sensitivity_vbus_sag.py` (`merge_logs.py` unchanged). Self-consistency check: the uncorrected gross energy recomputed by the tool equals `merge_logs.py` (largest relative difference 0.0e+00) over 1314 + 1314 blocks.

## Gas (3 sessions)
| Quantity | primary net idle (mJ) | corrected net idle (mJ) | net change | gross change |
|---|---|---|---|---|
| E_u head-only per update | 10.783 | 10.512 | -2.51 % | -1.05 % |
| E_u TinyOL per update | 0.72549 | 0.70736 | -2.50 % | -1.04 % |
| E_i per sample | 0.28215 | 0.27447 | -2.72 % | -1.26 % |
| E_d PH per sample | 5.2294e-05 | 5.1045e-05 | -2.39 % | -0.93 % |
| E_d ADWIN per sample | 0.0017377 | 0.0016971 | -2.33 % | -0.88 % |

Ratio r = E_u(TinyOL)/E_u(head-only): 0.06728 → 0.06729

| κ (n_d = 0) | primary | corrected | change |
|---|---|---|---|
| ph/head_only | 4.85e-06 | 4.856e-06 | +0.12 % |
| ph/tinyol | 7.208e-05 | 7.216e-05 | +0.11 % |
| adwin/head_only | 0.0001612 | 0.0001614 | +0.18 % |
| adwin/tinyol | 0.002395 | 0.002399 | +0.17 % |

| Block | V_bus interpolated from IDLE (V) | corrected V_bus (V) | mean current (mA) |
|---|---|---|---|
| infer | 4.893 | 4.831 | 73.5 |
| detect | 4.893 | 4.847 | 64.5 |
| adwin | 4.893 | 4.850 | 63.0 |
| update | 4.893 | 4.842 | 67.7 |

## CWRU (3 sessions)
| Quantity | primary net idle (mJ) | corrected net idle (mJ) | net change | gross change |
|---|---|---|---|---|
| E_u head-only per update | 17.685 | 17.24 | -2.52 % | -1.07 % |
| E_u TinyOL per update | 1.1663 | 1.1373 | -2.49 % | -1.04 % |
| E_i per sample | 0.055884 | 0.054438 | -2.59 % | -1.14 % |
| E_d PH per sample | 5.1627e-05 | 5.0407e-05 | -2.36 % | -0.91 % |
| E_d ADWIN per sample | 0.0015112 | 0.0014762 | -2.32 % | -0.87 % |

Ratio r = E_u(TinyOL)/E_u(head-only): 0.06595 → 0.06597

| κ (n_d = 0) | primary | corrected | change |
|---|---|---|---|
| ph/head_only | 2.919e-06 | 2.924e-06 | +0.16 % |
| ph/tinyol | 4.426e-05 | 4.432e-05 | +0.13 % |
| adwin/head_only | 8.545e-05 | 8.563e-05 | +0.20 % |
| adwin/tinyol | 0.001296 | 0.001298 | +0.17 % |

| Block | V_bus interpolated from IDLE (V) | corrected V_bus (V) | mean current (mA) |
|---|---|---|---|
| infer | 4.895 | 4.839 | 70.0 |
| detect | 4.895 | 4.850 | 63.9 |
| adwin | 4.895 | 4.853 | 62.7 |
| update | 4.895 | 4.844 | 67.7 |

## Conclusions
- The primary result **overestimates** the energy of running blocks by ≈ **2.3–2.7 % (net idle)** and ≈ **0.9–1.3 % (gross)**, almost uniformly across block types and across the two datasets.
- **The ratio r and every κ change by ≤ 0.2 %** ⇒ H4(i), the comparison of κ with κ\*, and the η decomposition do not depend on this correction.
- Absolute mJ: besides the ≈ ±5 % calibration uncertainty (nominal R), the primary result is ≈ 2.5 % above the corrected value.
- Limits of this analysis: R_source comes from three static points (up to 45 mA) and assumes linearity and no dynamics; the DUT current reaches ≈ 75–85 mA (extrapolation).

---

# Addendum — three-strategy sessions (`gas3_s1..3`, `cwru3_s1..3`; registration §7)

Same model, same R_source = 1.812 Ω (same calibration), same tool (`sensitivity_vbus_sag.py` extended to also compute replay when a log contains that strategy; re-running it on the three two-strategy CWRU sessions gives a JSON identical to the stored one). Same status: reported ALONGSIDE, not replacing the primary result (`gas3/summary.md`, `cwru3/summary.md`).

## Gas, 3 strategies (3 sessions)
| Quantity | primary net idle (mJ) | corrected net idle (mJ) | net change | gross change |
|---|---|---|---|---|
| E_u head-only per update | 10.684 | 10.416 | -2.51 % | -1.05 % |
| E_u TinyOL per update | 0.71391 | 0.69612 | -2.49 % | -1.03 % |
| E_u replay per update | 21.143 | 20.615 | -2.50 % | -1.04 % |
| E_i per sample | 0.28011 | 0.2725 | -2.72 % | -1.26 % |
| E_d PH per sample | 5.2314e-05 | 5.1067e-05 | -2.38 % | -0.92 % |
| E_d ADWIN per sample | 0.0017421 | 0.0017013 | -2.34 % | -0.88 % |

Ratio E_u(TinyOL)/E_u(head-only): 0.06682 → 0.06683 · **E_u(replay)/E_u(head-only): 1.97896 → 1.97917**

| κ (n_d = 0) | primary | corrected | change |
|---|---|---|---|
| ph/head_only | 4.897e-06 | 4.903e-06 | +0.13 % |
| ph/tinyol | 7.328e-05 | 7.336e-05 | +0.11 % |
| adwin/head_only | 0.0001631 | 0.0001633 | +0.17 % |
| adwin/tinyol | 0.00244 | 0.002444 | +0.16 % |
| ph/replay | 2.474e-06 | 2.477e-06 | +0.12 % |
| adwin/replay | 8.239e-05 | 8.253e-05 | +0.16 % |

## CWRU, 3 strategies (3 sessions)
| Quantity | primary net idle (mJ) | corrected net idle (mJ) | net change | gross change |
|---|---|---|---|---|
| E_u head-only per update | 17.296 | 16.862 | -2.51 % | -1.06 % |
| E_u TinyOL per update | 1.1674 | 1.1382 | -2.50 % | -1.05 % |
| E_u replay per update | 34.326 | 33.467 | -2.50 % | -1.05 % |
| E_i per sample | 0.055684 | 0.054239 | -2.59 % | -1.14 % |
| E_d PH per sample | 5.1814e-05 | 5.0583e-05 | -2.38 % | -0.92 % |
| E_d ADWIN per sample | 0.00151 | 0.0014748 | -2.33 % | -0.88 % |

Ratio E_u(TinyOL)/E_u(head-only): 0.06750 → 0.06751 · **E_u(replay)/E_u(head-only): 1.98464 → 1.98484**

| κ (n_d = 0) | primary | corrected | change |
|---|---|---|---|
| ph/head_only | 2.996e-06 | 3e-06 | +0.14 % |
| ph/tinyol | 4.438e-05 | 4.444e-05 | +0.13 % |
| adwin/head_only | 8.731e-05 | 8.747e-05 | +0.18 % |
| adwin/tinyol | 0.001293 | 0.001296 | +0.17 % |
| ph/replay | 1.509e-06 | 1.511e-06 | +0.13 % |
| adwin/replay | 4.399e-05 | 4.407e-05 | +0.17 % |

**Reading:** as in the two-strategy pilot — net idle is overestimated by ≈ 2.3–2.7 %, gross by ≈ 0.9–1.3 %, uniformly across block types; the ratios (including replay/head-only) and every κ change by ≤ 0.2 %.
