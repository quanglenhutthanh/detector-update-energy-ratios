/* Cost proxy for r = E_u(TinyOL) / E_u(head-only) (NOT energy).
 * (1) exact operation counts of one UPDATE as written in common/odcl_pilot.h (reset head + update),
 *     instrumented by counting inner-loop work; (2) host wall-clock ratio of the same C code.
 * Case (i): features of the W=128 window cached (as firmware: odcl_pilot.h:105-111 outside the marker).
 * Case (ii): the 128 backbone feature extractions are inside the UPDATE window.
 * build: cc -O2 -std=c99 -o /tmp/cp cost_proxy.c -lm && /tmp/cp
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <time.h>
#include "../common/odcl_core.h"

static double now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + 1e-9 * t.tv_nsec;
}

static float W1[ODCL_D_IN * ODCL_H1], b1[ODCL_H1], W2[ODCL_H1 * ODCL_H2], b2[ODCL_H2], mu[ODCL_D_IN], sd[ODCL_D_IN];
static float X[ODCL_W * ODCL_D_IN], Zw[ODCL_W * ODCL_H2];
static uint8_t yw[ODCL_W];
static volatile float sink;

static double run(int strat, int feat, int reps) {
  odcl_backbone_t bb = {W1, b1, W2, b2, mu, sd};
  odcl_head_t h0, h;
  for (int i = 0; i < ODCL_H2 * ODCL_C; i++) h0.W[i] = 0.01f * (float)((i * 7) % 13 - 6);
  for (int c = 0; c < ODCL_C; c++) h0.b[c] = 0.f;
  double t0 = now();
  for (int r = 0; r < reps; r++) {
    if (feat)
      for (int i = 0; i < ODCL_W; i++) odcl_features(&bb, X + i * ODCL_D_IN, Zw + i * ODCL_H2);
    h = h0;
    uint32_t rng = 1u + (uint32_t)r;
    if (strat == 0) odcl_update_head_only(&h, Zw, yw, ODCL_W, &rng);
    else odcl_update_tinyol(&h, Zw, yw, ODCL_W, &rng);
    sink = h.W[0];
  }
  return (now() - t0) / reps;
}

int main(void) {
  for (int i = 0; i < ODCL_D_IN * ODCL_H1; i++) W1[i] = 0.01f * (float)((i * 31) % 17 - 8);
  for (int i = 0; i < ODCL_H1 * ODCL_H2; i++) W2[i] = 0.01f * (float)((i * 11) % 19 - 9);
  for (int i = 0; i < ODCL_D_IN; i++) { mu[i] = 0.f; sd[i] = 1.f; }
  for (int i = 0; i < ODCL_W * ODCL_D_IN; i++) X[i] = (float)((i * 13) % 23 - 11) * 0.1f;
  for (int i = 0; i < ODCL_W * ODCL_H2; i++) Zw[i] = (float)((i * 5) % 7) * 0.1f;
  for (int i = 0; i < ODCL_W; i++) yw[i] = (uint8_t)(i % ODCL_C);
  /* operation counts per UPDATE (one reset + one update), from the loops in odcl_core.h */
  const double C = ODCL_C, D = ODCL_H2, Wn = ODCL_W;
  const double per_sample_mac = 2 * D * C;           /* logits + grad accumulation */
  const double step_fixed = (D * C + C) * 2;          /* memset grads + apply update */
  const double steps_head = ODCL_HEAD_EPOCHS * ((ODCL_W + ODCL_HEAD_BS - 1) / ODCL_HEAD_BS);
  const double mac_head = ODCL_HEAD_EPOCHS * Wn * per_sample_mac + steps_head * step_fixed;
  const double mac_tinyol = Wn * per_sample_mac + Wn * step_fixed;
  const double exp_head = ODCL_HEAD_EPOCHS * Wn * C, exp_tinyol = Wn * C;
  const double rng_head = ODCL_HEAD_EPOCHS * (Wn - 1), rng_tinyol = Wn - 1;
  const double reset = D * C + C;                      /* memcpy floats */
  const double feat = Wn * (ODCL_D_IN * (1 + ODCL_H1) + ODCL_H1 * ODCL_H2); /* z-score + 2 layers */
  printf("op counts per UPDATE:\n");
  printf("  head-only: MAC-like %.0f, expf %.0f, rng %.0f, reset %.0f\n", mac_head, exp_head, rng_head, reset);
  printf("  TinyOL   : MAC-like %.0f, expf %.0f, rng %.0f, reset %.0f\n", mac_tinyol, exp_tinyol, rng_tinyol, reset);
  printf("  feature extraction of the window: MAC-like %.0f\n", feat);
  for (int wexp = 10; wexp <= 40; wexp += 30) {
    double ch = mac_head + wexp * exp_head + 10 * rng_head + reset, ct = mac_tinyol + wexp * exp_tinyol + 10 * rng_tinyol + reset;
    printf("  weighted (expf=%d MAC, rng=10 MAC): r_i = %.4f, r_ii = %.4f\n", wexp, ct / ch, (ct + feat) / (ch + feat));
  }
  /* host timing */
  run(0, 0, 50); run(1, 0, 50);
  double th = run(0, 0, 2000), tt = run(1, 0, 20000);
  double thf = run(0, 1, 500), ttf = run(1, 1, 500);
  printf("host time per UPDATE: head-only %.1f us, TinyOL %.1f us -> r_i(host) = %.4f\n", 1e6 * th, 1e6 * tt, tt / th);
  printf("with features:        head-only %.1f us, TinyOL %.1f us -> r_ii(host) = %.4f\n", 1e6 * thf, 1e6 * ttf, ttf / thf);
  return 0;
}
