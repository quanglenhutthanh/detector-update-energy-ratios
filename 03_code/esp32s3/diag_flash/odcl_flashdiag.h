/* DIAGNOSTIC ONLY (timing, USB powered; NO energy, NOT part of the measurement firmware).
 * Question (registration §7): why does one Gas inference take 1688 us on the ESP32-S3 (4.55x CWRU) when the
 * operation count is only 1.61x and the Orin gives 1.62x?  Hypothesis: flash access. In the measurement firmware
 * both the backbone weights (Gas: W1 32 KB + W2 8 KB + mu/sd per seed; CWRU: 16 KB + 8 KB) and the target features
 * are `static const`, i.e. read from flash through the data cache.
 *
 * Same code path as the INFER block (odcl_features + odcl_predict from common/odcl_core.h, model header of the
 * measurement firmware, seed 0, hold-out order), run in four variants that differ ONLY in where the data live:
 *   A  weights flash, features flash   (= measurement firmware)
 *   B  weights RAM,   features flash
 *   C  weights flash, features RAM
 *   D  weights RAM,   features RAM
 * on the first FD_NT hold-out samples (FD_PASSES passes each, FD_ROUNDS rounds in rotating order), plus one pass
 * over the FULL hold-out for A and B (directly comparable to the session INFER block).
 * The checksum (predictions + bits of z[0]) must be identical for A-D: same arithmetic, different addresses.
 * HAL: uint32_t hal_micros(void); void hal_log(const char *line);
 */
#ifndef ODCL_FLASHDIAG_H
#define ODCL_FLASHDIAG_H
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef ODCL_DATASET_CWRU
#include "dut/odcl_model_cwru.h"
#else
#include "dut/odcl_model_gas.h"
#endif
#ifndef ODCL_D_IN
#define ODCL_D_IN ODCL_MODEL_D_IN
#endif
#ifndef ODCL_C
#define ODCL_C ODCL_MODEL_C
#endif
#include "common/odcl_core.h"
typedef char fd_dims_match_header[(ODCL_D_IN == ODCL_MODEL_D_IN && ODCL_C == ODCL_MODEL_C) ? 1 : -1];

#ifndef FD_NT
#define FD_NT 128
#endif
#ifndef FD_PASSES
#define FD_PASSES 8
#endif
#ifndef FD_ROUNDS
#define FD_ROUNDS 3
#endif

uint32_t hal_micros(void);
void hal_log(const char *line);

static float fd_W1[ODCL_D_IN * ODCL_H1], fd_b1[ODCL_H1], fd_W2[ODCL_H1 * ODCL_H2], fd_b2[ODCL_H2], fd_mu[ODCL_D_IN], fd_sd[ODCL_D_IN];
static float fd_X[FD_NT * ODCL_D_IN];
static float fd_z[ODCL_H2];

/* n samples x passes; idx != NULL: sample i = X + idx[i] * D_IN (flash table, hold-out order), else X + i * D_IN */
static uint32_t fd_run(const odcl_backbone_t *bb, const odcl_head_t *h, const float *X, const uint16_t *idx, int n,
                       int passes, uint32_t *chk) {
  uint32_t c = 0, t0 = hal_micros();
  for (int p = 0; p < passes; p++)
    for (int i = 0; i < n; i++) {
      const float *x = X + (size_t)(idx ? idx[i] : i) * ODCL_D_IN;
      uint32_t zb;
      odcl_features(bb, x, fd_z);
      memcpy(&zb, &fd_z[0], 4);
      c = c * 31u + (uint32_t)odcl_predict(h, fd_z) + zb;
    }
  uint32_t dt = hal_micros() - t0;
  *chk = c;
  return dt;
}

static inline void odcl_flashdiag(void) {
  char buf[220];
  const int k = 0;
  odcl_head_t h;
  memcpy(h.W, ODCL_Wh[k], sizeof h.W);
  memcpy(h.b, ODCL_bh[k], sizeof h.b);
  memcpy(fd_W1, ODCL_W1[k], sizeof fd_W1);
  memcpy(fd_b1, ODCL_b1[k], sizeof fd_b1);
  memcpy(fd_W2, ODCL_W2[k], sizeof fd_W2);
  memcpy(fd_b2, ODCL_b2[k], sizeof fd_b2);
  memcpy(fd_mu, ODCL_mu[k], sizeof fd_mu);
  memcpy(fd_sd, ODCL_sd[k], sizeof fd_sd);
  for (int i = 0; i < FD_NT; i++)
    memcpy(fd_X + (size_t)i * ODCL_D_IN, ODCL_B2_X + (size_t)ODCL_HOLD[k][i] * ODCL_D_IN, sizeof(float) * ODCL_D_IN);
  const odcl_backbone_t bbF = {ODCL_W1[k], ODCL_b1[k], ODCL_W2[k], ODCL_b2[k], ODCL_mu[k], ODCL_sd[k]};
  const odcl_backbone_t bbR = {fd_W1, fd_b1, fd_W2, fd_b2, fd_mu, fd_sd};
  snprintf(buf, sizeof buf, "HDR,odcl_flashdiag,dataset=" ODCL_DATASET ",model=" ODCL_MODEL_HASH
           ",d_in=%d,n_t=%d,passes=%d,rounds=%d,n_hold=%d,weights_bytes=%u,features_table_bytes=%u",
           ODCL_D_IN, FD_NT, FD_PASSES, FD_ROUNDS, ODCL_N_HOLD,
           (unsigned)(sizeof fd_W1 + sizeof fd_b1 + sizeof fd_W2 + sizeof fd_b2 + sizeof fd_mu + sizeof fd_sd),
           (unsigned)sizeof ODCL_B2_X);
  hal_log(buf);
  snprintf(buf, sizeof buf, "FDADDR,W1_flash=%p,W1_ram=%p,X_flash=%p,X_ram=%p", (const void *)ODCL_W1[k],
           (const void *)fd_W1, (const void *)ODCL_B2_X, (const void *)fd_X);
  hal_log(buf);
  const char *nm[4] = {"A", "B", "C", "D"};
  for (int r = 0; r < FD_ROUNDS; r++)
    for (int q = 0; q < 4; q++) {
      int v = (q + r) % 4; /* rotate the order between rounds */
      const odcl_backbone_t *bb = (v == 1 || v == 3) ? &bbR : &bbF;
      int xram = (v >= 2);
      uint32_t chk, dt = fd_run(bb, &h, xram ? fd_X : ODCL_B2_X, xram ? 0 : ODCL_HOLD[k], FD_NT, FD_PASSES, &chk);
      snprintf(buf, sizeof buf, "FD,%s,weights=%s,features=%s,round=%d,samples=%d,us_total=%lu,us_per_sample=%.2f,chk=%08lx",
               nm[v], (v == 1 || v == 3) ? "ram" : "flash", xram ? "ram" : "flash", r, FD_NT * FD_PASSES,
               (unsigned long)dt, (double)dt / (FD_NT * FD_PASSES), (unsigned long)chk);
      hal_log(buf);
    }
  for (int r = 0; r < FD_ROUNDS; r++)
    for (int v = 0; v < 2; v++) {
      uint32_t chk, dt = fd_run(v ? &bbR : &bbF, &h, ODCL_B2_X, ODCL_HOLD[k], ODCL_N_HOLD, 1, &chk);
      snprintf(buf, sizeof buf, "FDFULL,%s,weights=%s,features=flash,round=%d,samples=%d,us_total=%lu,us_per_sample=%.2f,chk=%08lx",
               v ? "B" : "A", v ? "ram" : "flash", r, ODCL_N_HOLD, (unsigned long)dt, (double)dt / ODCL_N_HOLD,
               (unsigned long)chk);
      hal_log(buf);
    }
  hal_log("END");
}
#endif
