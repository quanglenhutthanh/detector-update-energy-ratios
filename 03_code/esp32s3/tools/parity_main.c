/* Host build of odcl_core.h for the C<->Python parity test.
 * in.bin layout (float32 unless noted):
 *   int32 n, int32 seed
 *   W1[D_IN*64] b1[64] W2[64*32] b2[32] mu[D_IN] sd[D_IN] Wh[32*C] bh[C]
 *   X[n*D_IN]  y[n] (uint8)  err[n] (uint8, for PH)
 * out.bin: Z[n*32] pred[n](int32) Whead_only[32*C] bhead_only[C] Wtinyol[32*C] btinyol[C] ph_alarm(int32)
 * The update window is the first min(n,128) samples.
 */
#include <stdio.h>
#include <stdlib.h>
#include "../common/odcl_core.h"

static void rd(void *p, size_t sz, size_t n, FILE *f) {
  if (fread(p, sz, n, f) != n) { fprintf(stderr, "short read\n"); exit(2); }
}

int main(int argc, char **argv) {
  if (argc != 3) return 1;
  FILE *f = fopen(argv[1], "rb");
  int32_t n, seed;
  rd(&n, 4, 1, f); rd(&seed, 4, 1, f);
  static float W1[ODCL_D_IN * ODCL_H1], b1[ODCL_H1], W2[ODCL_H1 * ODCL_H2], b2[ODCL_H2], mu[ODCL_D_IN], sd[ODCL_D_IN];
  odcl_head_t h0;
  rd(W1, 4, ODCL_D_IN * ODCL_H1, f); rd(b1, 4, ODCL_H1, f); rd(W2, 4, ODCL_H1 * ODCL_H2, f); rd(b2, 4, ODCL_H2, f);
  rd(mu, 4, ODCL_D_IN, f); rd(sd, 4, ODCL_D_IN, f); rd(h0.W, 4, ODCL_H2 * ODCL_C, f); rd(h0.b, 4, ODCL_C, f);
  float *X = malloc(sizeof(float) * n * ODCL_D_IN);
  uint8_t *y = malloc(n), *err = malloc(n);
  rd(X, 4, (size_t)n * ODCL_D_IN, f); rd(y, 1, n, f); rd(err, 1, n, f);
  fclose(f);
  odcl_backbone_t bb = {W1, b1, W2, b2, mu, sd};
  float *Z = malloc(sizeof(float) * n * ODCL_H2);
  int32_t *pred = malloc(4 * n);
  for (int i = 0; i < n; i++) { odcl_features(&bb, X + i * ODCL_D_IN, Z + i * ODCL_H2); pred[i] = odcl_predict(&h0, Z + i * ODCL_H2); }
  int nw = n < ODCL_W ? n : ODCL_W;
  odcl_head_t ha = h0, ht = h0;
  uint32_t s1 = (uint32_t)seed, s2 = (uint32_t)seed;
  odcl_update_head_only(&ha, Z, y, nw, &s1);
  odcl_update_tinyol(&ht, Z, y, nw, &s2);
  odcl_ph_t ph; odcl_ph_reset(&ph);
  int32_t alarm = -1;
  for (int i = 0; i < n; i++) if (odcl_ph_update(&ph, (float)err[i])) { alarm = i; break; }
  FILE *g = fopen(argv[2], "wb");
  fwrite(Z, 4, (size_t)n * ODCL_H2, g); fwrite(pred, 4, n, g);
  fwrite(ha.W, 4, ODCL_H2 * ODCL_C, g); fwrite(ha.b, 4, ODCL_C, g);
  fwrite(ht.W, 4, ODCL_H2 * ODCL_C, g); fwrite(ht.b, 4, ODCL_C, g);
  fwrite(&alarm, 4, 1, g);
  fclose(g);
  return 0;
}
