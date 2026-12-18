/* Host build of the C detectors (odcl_core.h, float32) for the detector parity test (registration §7).
 * in.bin:  int32 n, uint8 err[n]          (0/1 prequential error stream)
 * stdout:  "PH,<i>" and "ADWIN,<i>" alarm indices; each detector is reset after its own alarm
 *          (as in host_analysis/cl_models.py run_stream, where the detector is reset after the update).
 * Build: cc -O2 -std=c99 -DODCL_ADWIN_CAP=16384 -o /tmp/dp detector_parity_main.c -lm
 */
#include <stdio.h>
#include <stdlib.h>
#include "../common/odcl_core.h"

static odcl_adwin_t ad;

int main(int argc, char **argv) {
  if (argc != 2) return 1;
  FILE *f = fopen(argv[1], "rb");
  if (!f) return 1;
  int32_t n;
  if (fread(&n, 4, 1, f) != 1) return 2;
  uint8_t *e = malloc((size_t)n);
  if (fread(e, 1, (size_t)n, f) != (size_t)n) return 2;
  fclose(f);
  odcl_ph_t ph;
  odcl_ph_reset(&ph);
  for (int i = 0; i < n; i++)
    if (odcl_ph_update(&ph, (float)e[i])) { printf("PH,%d\n", i); odcl_ph_reset(&ph); }
  odcl_adwin_reset(&ad);
  for (int i = 0; i < n; i++)
    if (odcl_adwin_update(&ad, e[i])) { printf("ADWIN,%d\n", i); odcl_adwin_reset(&ad); }
  return 0;
}
