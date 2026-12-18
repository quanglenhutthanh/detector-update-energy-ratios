/* Host dry-run of the full pilot protocol (same odcl_pilot.h as the DUT, stub HAL).
 * Build/run (gas):  cc -O2 -std=c99 -o /tmp/hp host_pilot.c -lm && /tmp/hp > dryrun_gas.txt
 *           (cwru): cc -O2 -std=c99 -DODCL_DATASET_CWRU -DODCL_D_IN=64 -DODCL_C=10 -o /tmp/hpc host_pilot.c -lm
 * Purpose: check the protocol end-to-end, obtain the expected acc_pre/acc_post (same float32 core as the DUT),
 * and drive tools/make_synthetic_log.py. Prints MK,<id>,<level> for markers, DL,<ms> for hal_delay_ms and
 * SL,<ms> for light sleep, plus every hal_log line.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdint.h>
#include <time.h>

void hal_marker(int id, int level) { printf("MK,%d,%d\n", id, level); }
uint32_t hal_micros(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint32_t)(t.tv_sec * 1000000ull + t.tv_nsec / 1000);
}
void hal_delay_ms(uint32_t ms) { printf("DL,%u\n", ms); }
void hal_light_sleep_ms(uint32_t ms) { printf("SL,%u\n", ms); }
void hal_log(const char *line) { puts(line); }

#include "../common/odcl_pilot.h"

int main(void) {
#ifdef ODCL_TIMING_ONLY
  odcl_timing();
#else
  odcl_session();
#endif
  return 0;
}
