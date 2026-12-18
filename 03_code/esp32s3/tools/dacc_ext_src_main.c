/* + source-retention columns (registration §7, exploratory): after y[n_b2] the input holds
 * int32 n_src, Xs[n_src*D_IN] (float32 raw), ys[n_src] (uint8) = held-out source set; extra output columns
 * acc_src_pre, acc_src_post_{head_only,tinyol,replay}. dacc_ext_replay_main.c is left untouched.
 * Host helper for the extended Δacc analysis WITH replay (registration §7). Derived from
 * dacc_ext_main.c (left untouched): same float32 core as the DUT (odcl_core.h + odcl_replay.h).
 * Extra input per window after idx[128]: Xbuf[128*D_IN] (float32, raw) ybuf[128] (uint8) = replay buffer.
 * Extra output column acc_post_replay (strat index 2 in the rng formula).
 * in.bin:  int32 seed_k, int32 n_b2, int32 n_win
 *          W1[D_IN*64] b1[64] W2[64*32] b2[32] mu[D_IN] sd[D_IN] Wh[32*C] bh[C]   (float32)
 *          X[n_b2*D_IN] (float32, raw)   y[n_b2] (uint8)
 *          n_win x { int32 j, uint16 idx[128] }   window = batch-2 positions, in stream order
 * stdout:  CSV  seed,window,n_hold,acc_pre,acc_post_head_only,acc_post_tinyol
 * Per window j: hold-out = batch 2 \ W_j; one update per strategy, rng = 1 + 1000k + 10j + strat
 * (identical formula to common/odcl_pilot.h, so window 0 == device rep 0).
 */
#include <stdio.h>
#include <stdlib.h>
#include "../common/odcl_core.h"
#include "../common/odcl_replay.h"

static void rd(void *p, size_t sz, size_t n, FILE *f) {
  if (fread(p, sz, n, f) != n) { fprintf(stderr, "short read\n"); exit(2); }
}

static float acc_hold(const odcl_head_t *h, const float *Z, const uint8_t *y, const uint8_t *in_win, int n) {
  int ok = 0, m = 0;
  for (int i = 0; i < n; i++) {
    if (in_win[i]) continue;
    m++;
    ok += odcl_predict(h, Z + (size_t)i * ODCL_H2) == y[i];
  }
  return (float)ok / (float)m;
}

int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return 1;
  int32_t k, n, nw;
  rd(&k, 4, 1, f); rd(&n, 4, 1, f); rd(&nw, 4, 1, f);
  static float W1[ODCL_D_IN * ODCL_H1], b1[ODCL_H1], W2[ODCL_H1 * ODCL_H2], b2[ODCL_H2], mu[ODCL_D_IN], sd[ODCL_D_IN];
  odcl_head_t h0;
  rd(W1, 4, ODCL_D_IN * ODCL_H1, f); rd(b1, 4, ODCL_H1, f); rd(W2, 4, ODCL_H1 * ODCL_H2, f); rd(b2, 4, ODCL_H2, f);
  rd(mu, 4, ODCL_D_IN, f); rd(sd, 4, ODCL_D_IN, f); rd(h0.W, 4, ODCL_H2 * ODCL_C, f); rd(h0.b, 4, ODCL_C, f);
  float *X = malloc(sizeof(float) * (size_t)n * ODCL_D_IN);
  uint8_t *y = malloc((size_t)n), *in_win = calloc((size_t)n, 1);
  rd(X, 4, (size_t)n * ODCL_D_IN, f); rd(y, 1, (size_t)n, f);
  odcl_backbone_t bb = {W1, b1, W2, b2, mu, sd};
  int32_t ns;
  rd(&ns, 4, 1, f);
  float *Xs = malloc(sizeof(float) * (size_t)ns * ODCL_D_IN), *Zs = malloc(sizeof(float) * (size_t)ns * ODCL_H2);
  uint8_t *ys = malloc((size_t)ns), *none = calloc((size_t)ns, 1);
  rd(Xs, 4, (size_t)ns * ODCL_D_IN, f); rd(ys, 1, (size_t)ns, f);
  for (int i = 0; i < ns; i++) odcl_features(&bb, Xs + (size_t)i * ODCL_D_IN, Zs + (size_t)i * ODCL_H2);
  float *Z = malloc(sizeof(float) * (size_t)n * ODCL_H2);
  for (int i = 0; i < n; i++) odcl_features(&bb, X + (size_t)i * ODCL_D_IN, Z + (size_t)i * ODCL_H2);
  static float Zw[ODCL_W * ODCL_H2];
  static uint8_t yw[ODCL_W];
  static float Xb[ODCL_REPLAY_K * ODCL_D_IN], Zb[ODCL_REPLAY_K * ODCL_H2];
  static uint8_t yb[ODCL_REPLAY_K];
  for (int w = 0; w < nw; w++) {
    int32_t j;
    uint16_t idx[ODCL_W];
    rd(&j, 4, 1, f); rd(idx, 2, ODCL_W, f);
    rd(Xb, 4, (size_t)ODCL_REPLAY_K * ODCL_D_IN, f); rd(yb, 1, ODCL_REPLAY_K, f);
    for (int i = 0; i < ODCL_REPLAY_K; i++) odcl_features(&bb, Xb + (size_t)i * ODCL_D_IN, Zb + (size_t)i * ODCL_H2);
    for (int i = 0; i < ODCL_W; i++) {
      in_win[idx[i]] = 1;
      memcpy(Zw + i * ODCL_H2, Z + (size_t)idx[i] * ODCL_H2, sizeof(float) * ODCL_H2);
      yw[i] = y[idx[i]];
    }
    float pre = acc_hold(&h0, Z, y, in_win, n), post[3], spost[3], spre = acc_hold(&h0, Zs, ys, none, ns);
    for (int s = 0; s < 3; s++) {
      odcl_head_t h = h0;
      uint32_t rng = 1u + 1000u * (uint32_t)k + 10u * (uint32_t)j + (uint32_t)s;
      if (s == 0) odcl_update_head_only(&h, Zw, yw, ODCL_W, &rng);
      else if (s == 1) odcl_update_tinyol(&h, Zw, yw, ODCL_W, &rng);
      else odcl_update_replay(&h, Zw, yw, ODCL_W, Zb, yb, ODCL_REPLAY_K, &rng);
      post[s] = acc_hold(&h, Z, y, in_win, n);
      spost[s] = acc_hold(&h, Zs, ys, none, ns);
    }
    printf("%d,%d,%d,%.6f,%.6f,%.6f,%.6f,%d,%.6f,%.6f,%.6f,%.6f\n", k, j, n - ODCL_W, (double)pre, (double)post[0],
           (double)post[1], (double)post[2], ns, (double)spre, (double)spost[0], (double)spost[1], (double)spost[2]);
    for (int i = 0; i < ODCL_W; i++) in_win[idx[i]] = 0;
  }
  fclose(f);
  return 0;
}
