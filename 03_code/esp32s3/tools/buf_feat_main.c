/* Host helper for tools/export_replay_buffer.py: features of n raw rows with the DUT float32 core (odcl_core.h).
 * in.bin: int32 n, W1 b1 W2 b2 mu sd (float32), X[n*D_IN] (float32 raw).  stdout: n*ODCL_H2 float32 (binary). */
#include <stdio.h>
#include <stdlib.h>
#include "../common/odcl_core.h"
static void rd(void *p, size_t sz, size_t n, FILE *f) {
  if (fread(p, sz, n, f) != n) { fprintf(stderr, "short read\n"); exit(2); }
}
int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return 1;
  int32_t n;
  rd(&n, 4, 1, f);
  static float W1[ODCL_D_IN * ODCL_H1], b1[ODCL_H1], W2[ODCL_H1 * ODCL_H2], b2[ODCL_H2], mu[ODCL_D_IN], sd[ODCL_D_IN];
  rd(W1, 4, ODCL_D_IN * ODCL_H1, f); rd(b1, 4, ODCL_H1, f); rd(W2, 4, ODCL_H1 * ODCL_H2, f); rd(b2, 4, ODCL_H2, f);
  rd(mu, 4, ODCL_D_IN, f); rd(sd, 4, ODCL_D_IN, f);
  odcl_backbone_t bb = {W1, b1, W2, b2, mu, sd};
  float x[ODCL_D_IN], z[ODCL_H2];
  for (int i = 0; i < n; i++) {
    rd(x, 4, ODCL_D_IN, f);
    odcl_features(&bb, x, z);
    fwrite(z, 4, ODCL_H2, stdout);
  }
  return 0;
}
