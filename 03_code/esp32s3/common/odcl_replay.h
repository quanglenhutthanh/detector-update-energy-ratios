/* "replay" strategy (registration §3.2): like head-only, but every minibatch mixes ODCL_HEAD_BS/2 window samples
 * with ODCL_HEAD_BS/2 samples drawn with replacement from a reservoir buffer of past samples (k = 128).
 * Same structure as update_replay() in host_analysis/cl_models.py; features of window and buffer are cached
 * (backbone frozen), like the window features of head-only.
 *
 * Deliberately a SEPARATE header: a build that does not include it is unaffected, in particular the Gas / CWRU
 * 2-strategy pilot firmware. float32, no malloc. */
#ifndef ODCL_REPLAY_H
#define ODCL_REPLAY_H
#include "odcl_core.h"

#ifndef ODCL_REPLAY_K
#define ODCL_REPLAY_K 128
#endif

/* softmax cross-entropy gradient of one sample accumulated into gW / gb (already divided by the batch size nt) */
static inline void odcl_grad_acc(const odcl_head_t *hd, const float *z, int label, int nt, float *gW, float *gb) {
  float o[ODCL_C], m, sum = 0.f;
  odcl_logits(hd, z, o);
  m = o[0];
  for (int c = 1; c < ODCL_C; c++) m = o[c] > m ? o[c] : m;
  for (int c = 0; c < ODCL_C; c++) { o[c] = expf(o[c] - m); sum += o[c]; }
  for (int c = 0; c < ODCL_C; c++) o[c] /= sum;
  o[label] -= 1.f;
  for (int c = 0; c < ODCL_C; c++) o[c] /= (float)nt;
  for (int k = 0; k < ODCL_H2; k++)
    for (int c = 0; c < ODCL_C; c++) gW[k * ODCL_C + c] += z[k] * o[c];
  for (int c = 0; c < ODCL_C; c++) gb[c] += o[c];
}

/* one SGD step on a mixed minibatch: na samples ia[] of (Za, ya) followed by nb samples ib[] of (Zb, yb) */
static inline void odcl_sgd_step_mixed(odcl_head_t *hd, const float *Za, const uint8_t *ya, const uint16_t *ia, int na,
                                      const float *Zb, const uint8_t *yb, const uint16_t *ib, int nb, float lr) {
  float gW[ODCL_H2 * ODCL_C], gb[ODCL_C];
  memset(gW, 0, sizeof gW);
  memset(gb, 0, sizeof gb);
  for (int s = 0; s < na; s++) odcl_grad_acc(hd, Za + (int)ia[s] * ODCL_H2, ya[ia[s]], na + nb, gW, gb);
  for (int s = 0; s < nb; s++) odcl_grad_acc(hd, Zb + (int)ib[s] * ODCL_H2, yb[ib[s]], na + nb, gW, gb);
  for (int i = 0; i < ODCL_H2 * ODCL_C; i++) hd->W[i] -= lr * gW[i];
  for (int c = 0; c < ODCL_C; c++) hd->b[c] -= lr * gb[c];
}

/* replay: ODCL_HEAD_EPOCHS epochs; per epoch one permutation of the n (<= ODCL_W) window samples, consumed
 * ODCL_HEAD_BS/2 at a time; each step draws as many buffer indices (xorshift32 % nbuf, after the permutation). */
static inline void odcl_update_replay(odcl_head_t *hd, const float *Zw, const uint8_t *yw, int n, const float *Zbuf,
                                     const uint8_t *ybuf, int nbuf, uint32_t *rng) {
  enum { ODCL_REPLAY_HALF = ODCL_HEAD_BS / 2 };
  uint16_t p[ODCL_W], jb[ODCL_REPLAY_HALF];
  for (int e = 0; e < ODCL_HEAD_EPOCHS; e++) {
    odcl_perm(p, n, rng);
    for (int s = 0; s < n; s += ODCL_REPLAY_HALF) {
      int m = (n - s) < ODCL_REPLAY_HALF ? (n - s) : ODCL_REPLAY_HALF;
      for (int q = 0; q < m; q++) jb[q] = (uint16_t)(odcl_xs32(rng) % (uint32_t)nbuf);
      odcl_sgd_step_mixed(hd, Zw, yw, p + s, m, Zbuf, ybuf, jb, m, ODCL_HEAD_LR);
    }
  }
}

#endif /* ODCL_REPLAY_H */
