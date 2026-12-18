/* portable on-device CL core (no malloc, float32).
 * Mirrors 03_code/host_analysis/cl_models.py (registration §3.2–3.3). Parity-tested on host by
 * 03_code/esp32s3/tools/test_c_parity.py (clang build of tools/parity_main.c).
 *
 * Model: x[D_IN] -> z-score -> 64 ReLU -> 32 ReLU (frozen backbone) -> head 32 -> C (trainable)
 * Strategies: head-only (20 epochs, minibatch 16, lr 0.05) | TinyOL (1 pass, batch 1, lr 0.01)
 * Detector:  one-sided Page-Hinkley on 0/1 prequential error (delta 0.005, lambda 20, min 30)
 */
#ifndef ODCL_CORE_H
#define ODCL_CORE_H
#include <stdint.h>
#include <string.h>
#include <math.h>

#ifndef ODCL_D_IN
#define ODCL_D_IN 128
#endif
#ifndef ODCL_C
#define ODCL_C 6
#endif
#define ODCL_H1 64
#define ODCL_H2 32
#define ODCL_W 128
#define ODCL_HEAD_LR 0.05f
#define ODCL_HEAD_EPOCHS 20
#define ODCL_HEAD_BS 16
#define ODCL_TINYOL_LR 0.01f

typedef struct {
  const float *W1, *b1;  /* [D_IN*H1] row-major (in x out), [H1] */
  const float *W2, *b2;  /* [H1*H2], [H2] */
  const float *mu, *sd;  /* [D_IN] */
} odcl_backbone_t;

typedef struct {
  float W[ODCL_H2 * ODCL_C]; /* row-major (in x out) */
  float b[ODCL_C];
} odcl_head_t;

/* ---------------------------------------------------------------- inference */
static inline void odcl_features(const odcl_backbone_t *bb, const float *x, float *z) {
  float xs[ODCL_D_IN], h[ODCL_H1];
  for (int i = 0; i < ODCL_D_IN; i++) xs[i] = (x[i] - bb->mu[i]) / bb->sd[i];
  for (int j = 0; j < ODCL_H1; j++) h[j] = bb->b1[j];
  for (int i = 0; i < ODCL_D_IN; i++) {
    const float xi = xs[i];
    const float *w = bb->W1 + i * ODCL_H1;
    for (int j = 0; j < ODCL_H1; j++) h[j] += xi * w[j];
  }
  for (int j = 0; j < ODCL_H1; j++) h[j] = h[j] > 0.f ? h[j] : 0.f;
  for (int k = 0; k < ODCL_H2; k++) z[k] = bb->b2[k];
  for (int j = 0; j < ODCL_H1; j++) {
    const float hj = h[j];
    const float *w = bb->W2 + j * ODCL_H2;
    for (int k = 0; k < ODCL_H2; k++) z[k] += hj * w[k];
  }
  for (int k = 0; k < ODCL_H2; k++) z[k] = z[k] > 0.f ? z[k] : 0.f;
}

static inline void odcl_logits(const odcl_head_t *hd, const float *z, float *o) {
  for (int c = 0; c < ODCL_C; c++) o[c] = hd->b[c];
  for (int k = 0; k < ODCL_H2; k++) {
    const float zk = z[k];
    const float *w = hd->W + k * ODCL_C;
    for (int c = 0; c < ODCL_C; c++) o[c] += zk * w[c];
  }
}

static inline int odcl_predict(const odcl_head_t *hd, const float *z) {
  float o[ODCL_C];
  odcl_logits(hd, z, o);
  int best = 0;
  for (int c = 1; c < ODCL_C; c++)
    if (o[c] > o[best]) best = c;
  return best;
}

/* ---------------------------------------------------------------- training */
/* one SGD step of softmax cross-entropy on a minibatch (idx[0..n-1] into Z/y) */
static inline void odcl_sgd_step(odcl_head_t *hd, const float *Z, const uint8_t *y, const uint16_t *idx, int n,
                                float lr) {
  float gW[ODCL_H2 * ODCL_C], gb[ODCL_C];
  memset(gW, 0, sizeof gW);
  memset(gb, 0, sizeof gb);
  for (int s = 0; s < n; s++) {
    const float *z = Z + (int)idx[s] * ODCL_H2;
    float o[ODCL_C], m, sum = 0.f;
    odcl_logits(hd, z, o);
    m = o[0];
    for (int c = 1; c < ODCL_C; c++) m = o[c] > m ? o[c] : m;
    for (int c = 0; c < ODCL_C; c++) { o[c] = expf(o[c] - m); sum += o[c]; }
    for (int c = 0; c < ODCL_C; c++) o[c] /= sum;
    o[y[idx[s]]] -= 1.f;
    for (int c = 0; c < ODCL_C; c++) o[c] /= (float)n;
    for (int k = 0; k < ODCL_H2; k++)
      for (int c = 0; c < ODCL_C; c++) gW[k * ODCL_C + c] += z[k] * o[c];
    for (int c = 0; c < ODCL_C; c++) gb[c] += o[c];
  }
  for (int i = 0; i < ODCL_H2 * ODCL_C; i++) hd->W[i] -= lr * gW[i];
  for (int c = 0; c < ODCL_C; c++) hd->b[c] -= lr * gb[c];
}

/* xorshift32 + Fisher–Yates; identical generator in tools/test_c_parity.py */
static inline uint32_t odcl_xs32(uint32_t *s) {
  uint32_t x = *s;
  x ^= x << 13; x ^= x >> 17; x ^= x << 5;
  return *s = x;
}
static inline void odcl_perm(uint16_t *p, int n, uint32_t *s) {
  for (int i = 0; i < n; i++) p[i] = (uint16_t)i;
  for (int i = n - 1; i > 0; i--) {
    int j = (int)(odcl_xs32(s) % (uint32_t)(i + 1));
    uint16_t t = p[i]; p[i] = p[j]; p[j] = t;
  }
}

/* head-only: ODCL_HEAD_EPOCHS epochs of minibatch SGD over the n (<=ODCL_W) cached window features */
static inline void odcl_update_head_only(odcl_head_t *hd, const float *Zw, const uint8_t *yw, int n, uint32_t *rng) {
  uint16_t p[ODCL_W];
  for (int e = 0; e < ODCL_HEAD_EPOCHS; e++) {
    odcl_perm(p, n, rng);
    for (int s = 0; s < n; s += ODCL_HEAD_BS) {
      int m = (n - s) < ODCL_HEAD_BS ? (n - s) : ODCL_HEAD_BS;
      odcl_sgd_step(hd, Zw, yw, p + s, m, ODCL_HEAD_LR);
    }
  }
}

/* TinyOL (Ren et al. 2021): one pass, batch 1, over the window, on the OL layer (initialised from head) */
static inline void odcl_update_tinyol(odcl_head_t *hd, const float *Zw, const uint8_t *yw, int n, uint32_t *rng) {
  uint16_t p[ODCL_W];
  odcl_perm(p, n, rng);
  for (int s = 0; s < n; s++) odcl_sgd_step(hd, Zw, yw, p + s, 1, ODCL_TINYOL_LR);
}

/* ---------------------------------------------------------------- Page-Hinkley */
typedef struct { int n; float mean, cum, cmin; } odcl_ph_t;
#define ODCL_PH_DELTA 0.005f
#define ODCL_PH_LAMBDA 20.0f
#define ODCL_PH_MIN 30
static inline void odcl_ph_reset(odcl_ph_t *d) { d->n = 0; d->mean = d->cum = d->cmin = 0.f; }
static inline int odcl_ph_update(odcl_ph_t *d, float x) {
  d->n++;
  d->mean += (x - d->mean) / (float)d->n;
  d->cum += x - d->mean - ODCL_PH_DELTA;
  if (d->cum < d->cmin) d->cmin = d->cum;
  return d->n >= ODCL_PH_MIN && (d->cum - d->cmin) > ODCL_PH_LAMBDA;
}

/* ---------------------------------------------------------------- ADWIN (full-window variant)
 * Same algorithm as host_analysis/cl_models.py:127-168 (registration §3.3 + §7: delta 0.002, check every 32 samples,
 * min sub-window 5, alarm only when the newer sub-window has the higher error), float32 arithmetic
 * (ESP32-S3 has a single-precision FPU only). Input is the 0/1 prequential error, stored as uint8 in a ring
 * buffer of ODCL_ADWIN_CAP samples (pilot: cap = hold-out length, never reached because the detector is reset
 * every pass; host parity harness compiles a larger cap). Cost of one check is O(window length).
 */
#ifndef ODCL_ADWIN_CAP
#define ODCL_ADWIN_CAP 2048
#endif
#define ODCL_ADWIN_DELTA 0.002f
#define ODCL_ADWIN_CLOCK 32
#define ODCL_ADWIN_MINSUB 5
typedef struct {
  int n, head;          /* window length, index of the oldest sample */
  uint32_t t, sum;      /* samples seen since reset, number of errors in the window */
  uint8_t w[ODCL_ADWIN_CAP];
} odcl_adwin_t;

static inline void odcl_adwin_reset(odcl_adwin_t *d) { d->n = d->head = 0; d->t = d->sum = 0; }

/* pure check (does not modify the window): returns n0 (> 0) of the oldest admissible cut or 0;
 * *up = 1 when the newer sub-window has the higher mean */
static inline int odcl_adwin_check(const odcl_adwin_t *d, int *up) {
  const int n = d->n;
  if (n < 2 * ODCL_ADWIN_MINSUB) return 0;
  const float p = (float)d->sum / (float)n;
  const float var = p - p * p;                                   /* population variance of 0/1 data */
  const float ln = logf(2.0f / (ODCL_ADWIN_DELTA / (float)n));
  uint32_t c = 0;
  int idx = d->head;
  for (int n0 = 1; n0 <= n - ODCL_ADWIN_MINSUB; n0++) {
    c += d->w[idx];
    if (++idx == ODCL_ADWIN_CAP) idx = 0;
    if (n0 < ODCL_ADWIN_MINSUB) continue;
    const int n1 = n - n0;
    const float mu0 = (float)c / (float)n0, mu1 = (float)(d->sum - c) / (float)n1;
    const float m = 1.0f / (1.0f / (float)n0 + 1.0f / (float)n1);
    const float eps = sqrtf(2.0f / m * var * ln) + 2.0f / (3.0f * m) * ln;
    if (fabsf(mu0 - mu1) > eps) {
      *up = mu1 > mu0;
      return n0;
    }
  }
  return 0;
}

static inline void odcl_adwin_push(odcl_adwin_t *d, uint8_t x) {
  if (d->n == ODCL_ADWIN_CAP) { /* cap reached: drop the oldest sample (not reached in the pilot) */
    d->sum -= d->w[d->head];
    if (++d->head == ODCL_ADWIN_CAP) d->head = 0;
    d->n--;
  }
  int tail = d->head + d->n;
  if (tail >= ODCL_ADWIN_CAP) tail -= ODCL_ADWIN_CAP;
  d->w[tail] = x;
  d->n++;
  d->sum += x;
  d->t++;
}

/* returns 1 on alarm (error increase) */
static inline int odcl_adwin_update(odcl_adwin_t *d, uint8_t x) {
  odcl_adwin_push(d, x);
  if (d->t % ODCL_ADWIN_CLOCK) return 0;
  int alarm = 0, up = 0, k;
  while ((k = odcl_adwin_check(d, &up)) > 0) {
    if (up) alarm = 1;
    for (int i = 0; i < k; i++) {
      d->sum -= d->w[d->head];
      if (++d->head == ODCL_ADWIN_CAP) d->head = 0;
    }
    d->n -= k;
  }
  return alarm;
}

#endif /* ODCL_CORE_H */
