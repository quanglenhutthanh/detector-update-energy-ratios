# ESP32-S3 flash-placement timing test — results

> TIMING test (USB, `micros()`); no energy is measured. Specification and reading criteria: registration §7 (row written before the test was run).
> Firmware: `03_code/esp32s3/diag_flash/` (env `gas`, `cwru`), flashed on the DUT board.
> **Source of the numbers: monitor screenshots** (`gas_monitor.png`, `cwru_monitor.png` in this folder; two identifiers masked, numbers untouched). The numbers below were transcribed by hand from the screenshots; there is no text log.

Cache configuration (DIAG line, cwru build): 240 MHz, -O2, **dcache 32 768 bytes**, 8 ways, 32-byte lines; icache 16 384 bytes.
Backbone weights of one seed: **Gas 42 368 bytes (> dcache)**, **CWRU 25 472 bytes (< dcache)**. Feature table: Gas 636 928 bytes, CWRU 304 128 bytes.

## µs per sample (128 samples × 8 passes; rounds visible in the screenshots)

| variant | weights | features | Gas | CWRU |
|---|---|---|---|---|
| A (= measurement firmware) | flash | flash | 1685.22 · 1685.23 (rounds 1 and 2; round 0 not in the screenshot) | 369.17 · 368.62 · 368.64 |
| B | RAM | flash | 580.01 · 580.01 · 580.01 | 353.98 · 353.97 · 353.98 |
| C | flash | RAM | 1672.66 · 1672.65 · 1672.66 | 353.16 · 353.16 · 352.51 |
| D | RAM | RAM | 572.30 · 572.30 · 572.30 | 352.49 · 352.50 · 352.49 |

Full held-out set (FDFULL), CWRU: A 369.23 · 369.24 · 369.23; B 356.46 (3 rounds). **Gas: the FDFULL lines are not in the screenshot** (it was taken before they were printed).
Checksums agree across A–D within each dataset (Gas `27c047f0`, CWRU `abec6990`; CWRU full set `c7b3cd5c`) ⇒ same computation, only the data addresses differ. The Gas checksum matches the logic run on the host; the CWRU checksum **differs** from the host (`7856bc48` on an aarch64 host) — the checksum includes the bits of z[0], so it is sensitive to floating-point rounding differences between the two platforms; this does not affect the A–D comparison within the same device (device–host accuracy of the measurement sessions still agrees to 0.000 points). Not investigated further.

## Reading by the criteria declared in advance

| criterion | value | conclusion |
|---|---|---|
| (i-a) Gas t_A / t_D ≥ 2 | 1685.2 / 572.3 = **2.94** | met |
| (i-b) Gas/CWRU ratio of t_D in [1.3; 2.0] | 572.30 / 352.49 = **1.62** (operation count: 1.61; Orin: 1.62) | met |
| (ii) component | Gas: t_A − t_B = 1105 µs; t_A − t_C = 13 µs | **weights**, not the feature table |
| (iii) refuted if t_A / t_D < 1.3 on Gas | 2.94 | not refuted |
| (iv) validity: full-set t_A within ±15 % of the session value | CWRU 369.2 vs 371 (−0.5 %) — met. Gas: FDFULL not in the screenshot ⇒ **not checked to the letter**; t_A on 128 samples = 1685 vs 1688 (−0.2 %) | CWRU met · Gas substitute value only |

**Conclusion: the flash hypothesis is SUPPORTED by criterion (i).** Gas inference on the ESP32-S3 is 2.94 times slower than with the weights in RAM; on CWRU only 1.05 times (368.6 / 352.5).
Consistent with the mechanism: the Gas weights (42 KB) exceed the 32 KB data cache, so every sample reloads them from flash, while the CWRU weights (25 KB) fit. The test does not measure cache misses directly, so this mechanism is the explanation most consistent with the data, not a direct measurement.

## Consequences for the analysis

- The Gas E_i/E_u difference between the two devices (ESP32-S3 0.0262; Orin 0.0078) is a property of the firmware's memory layout on the MCU, not of the algorithm: if Gas inference time fell 2.94 times at unchanged power (an assumption, not measured), E_i/E_u ≈ 0.0089 — close to the Orin value.
- The reported E_i numbers of the measurement sessions are **kept** (the measurement firmware placing the weights in flash is part of the measured system).
- The UPDATE blocks are not affected (they run on features cached in RAM and a head of 0.8–1.3 KB), consistent with the between-strategy E_u ratios agreeing across the two devices.
- Not explained: ADWIN is relatively slow on the ESP32-S3 (≈ 225 times the Orin, other blocks 50–63 times) — not covered by this test.
