/* Host build of odcl_replay.h for the C<->Python parity test of the replay update.
 * in.bin (float32 unless noted): int32 n, int32 seed, int32 nbuf,
 *   W1 b1 W2 b2 mu sd Wh bh, X[n*D_IN] y[n](uint8), Xbuf[nbuf*D_IN] ybuf[nbuf](uint8)
 * out.bin: Wreplay[32*C] breplay[C].  Window = first min(n, 128) samples. */
#include <stdio.h>
#include <stdlib.h>
#include "../common/odcl_replay.h"

static void rd(void *p, size_t sz, size_t n, FILE *f) {
  if (fread(p, sz, n, f) != n) { fprintf(stderr, "short read\n"); exit(2); }
}

int main(int argc, char **argv) {
  if (argc != 3) return 1;
  FILE *f = fopen(argv[1], "rb");
  int32_t n, seed, nbuf;
  rd(&n, 4, 1, f); rd(&seed, 4, 1, f); rd(&nbuf, 4, 1, f);
  static float W1[ODCL_D_IN * ODCL_H1], b1[ODCL_H1], W2[ODCL_H1 * ODCL_H2], b2[ODCL_H2], mu[ODCL_D_IN], sd[ODCL_D_IN];
  odcl_head_t h;
  rd(W1, 4, ODCL_D_IN * ODCL_H1, f); rd(b1, 4, ODCL_H1, f); rd(W2, 4, ODCL_H1 * ODCL_H2, f); rd(b2, 4, ODCL_H2, f);
  rd(mu, 4, ODCL_D_IN, f); rd(sd, 4, ODCL_D_IN, f); rd(h.W, 4, ODCL_H2 * ODCL_C, f); rd(h.b, 4, ODCL_C, f);
  float *X = malloc(sizeof(float) * n * ODCL_D_IN), *Xb = malloc(sizeof(float) * nbuf * ODCL_D_IN);
  uint8_t *y = malloc(n), *yb = malloc(nbuf);
  rd(X, 4, (size_t)n * ODCL_D_IN, f); rd(y, 1, n, f); rd(Xb, 4, (size_t)nbuf * ODCL_D_IN, f); rd(yb, 1, nbuf, f);
  fclose(f);
  odcl_backbone_t bb = {W1, b1, W2, b2, mu, sd};
  float *Z = malloc(sizeof(float) * n * ODCL_H2), *Zb = malloc(sizeof(float) * nbuf * ODCL_H2);
  for (int i = 0; i < n; i++) odcl_features(&bb, X + i * ODCL_D_IN, Z + i * ODCL_H2);
  for (int i = 0; i < nbuf; i++) odcl_features(&bb, Xb + i * ODCL_D_IN, Zb + i * ODCL_H2);
  uint32_t s = (uint32_t)seed;
  odcl_update_replay(&h, Z, y, n < ODCL_W ? n : ODCL_W, Zb, yb, nbuf, &s);
  FILE *g = fopen(argv[2], "wb");
  fwrite(h.W, 4, ODCL_H2 * ODCL_C, g); fwrite(h.b, 4, ODCL_C, g);
  fclose(g);
  return 0;
}
