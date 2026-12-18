/* session runner for Linux / Jetson Orin Nano (registration §7, Orin tier: block sizes, power mode and validity
 * rules are fixed there; this file provides the mechanism).
 *
 * Same computation and same protocol as the ESP32-S3 DUT: common/odcl_pilot.h (+ odcl_core.h, odcl_replay.h), built
 * with -DODCL_WITH_REPLAY (3 strategies, 150 runs). Differences, all in this HAL:
 *   - markers are not GPIOs: every marker edge is time-stamped (CLOCK_MONOTONIC) in RAM and written to the event
 *     log at the next hal_log (never inside a marked window);
 *   - power is read by a sampler thread from the on-board INA3221 through hwmon sysfs (bus voltage mV and current
 *     mA of every labelled channel), time-stamped on the same clock, written to <out>.power.csv;
 *   - there is no light-sleep: SLEEP blocks are plain sleeps like IDLE (reported as such);
 *   - the work thread and the sampler thread are pinned to different CPUs.
 * Output: <out>.events.log   lines  M,<t_us>,<marker_id>,<level>   and   D,<t_us>,<protocol line>
 *         <out>.power.csv    lines  <t_us>,<channel>,<mV>,<mA>     (+ '#' header lines with channel labels)
 * Build (done by run.sh):  gcc -O2 -std=gnu11 -pthread -DODCL_WITH_REPLAY [dataset + N flags] orin_session.c -lm
 *   -DODCL_TIMING_ONLY : prints TIMING lines to stdout (no sampler), used to choose the block sizes.
 * Run: ./orin_session --out <prefix> [--period-us 5000] [--fake] [--probe <seconds>]
 *   --fake  : no hwmon; synthetic sensor (off-device tests only — never for measurements)
 *   --probe : no protocol; <seconds> idle then <seconds> busy loop on the work CPU, to characterise the sensor.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static FILE *g_ev;
static uint64_t g_t0;
static int g_echo;

static uint64_t now_us(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint64_t)t.tv_sec * 1000000ull + (uint64_t)(t.tv_nsec / 1000);
}

#define MKBUF 64
static struct { uint64_t t; int id, lv; } g_mk[MKBUF];
static int g_nmk, g_mk_lost;

void hal_marker(int id, int level) {
  if (g_nmk < MKBUF) {
    g_mk[g_nmk].t = now_us() - g_t0;
    g_mk[g_nmk].id = id;
    g_mk[g_nmk].lv = level;
    g_nmk++;
  } else {
    g_mk_lost++;
  }
}
uint32_t hal_micros(void) { return (uint32_t)(now_us() - g_t0); }
void hal_delay_ms(uint32_t ms) {
  struct timespec ts = {ms / 1000, (long)(ms % 1000) * 1000000L};
  while (nanosleep(&ts, &ts) != 0 && errno == EINTR) {}
}
void hal_light_sleep_ms(uint32_t ms) { hal_delay_ms(ms); } /* no light-sleep state on Linux */
void hal_log(const char *line) {
  if (g_ev) {
    for (int i = 0; i < g_nmk; i++)
      fprintf(g_ev, "M,%llu,%d,%d\n", (unsigned long long)g_mk[i].t, g_mk[i].id, g_mk[i].lv);
    fprintf(g_ev, "D,%llu,%s\n", (unsigned long long)(now_us() - g_t0), line);
    fflush(g_ev);
  }
  g_nmk = 0;
  if (g_echo || !g_ev) { puts(line); fflush(stdout); }
}

#include "../esp32s3/common/odcl_pilot.h"

/* ------------------------------------------------------------------ power sampler (INA3221 via hwmon sysfs) */
#define MAXCH 12
static struct { int fv, fi; char label[64], dir[300]; } g_ch[MAXCH];
static int g_nch, g_fake;
static volatile int g_stop;
static long g_period_us = 5000;
static FILE *g_pw;
static int g_cpu_work = -1, g_cpu_samp = -1;

static int read_first_line(const char *path, char *buf, size_t n) {
  FILE *f = fopen(path, "r");
  if (!f) return -1;
  if (!fgets(buf, (int)n, f)) { fclose(f); return -1; }
  fclose(f);
  buf[strcspn(buf, "\r\n")] = 0;
  return 0;
}

static void discover(void) {
  DIR *d = opendir("/sys/class/hwmon");
  struct dirent *e;
  char p[400], name[64];
  if (!d) return;
  while ((e = readdir(d)) && g_nch < MAXCH) {
    if (strncmp(e->d_name, "hwmon", 5)) continue;
    snprintf(p, sizeof p, "/sys/class/hwmon/%s/name", e->d_name);
    if (read_first_line(p, name, sizeof name) || !strstr(name, "ina3221")) continue;
    for (int i = 1; i <= 8 && g_nch < MAXCH; i++) {
      char pv[400], pi[400], lab[64];
      snprintf(pv, sizeof pv, "/sys/class/hwmon/%s/in%d_input", e->d_name, i);
      snprintf(pi, sizeof pi, "/sys/class/hwmon/%s/curr%d_input", e->d_name, i);
      int fv = open(pv, O_RDONLY), fi = open(pi, O_RDONLY);
      if (fv < 0 || fi < 0) { if (fv >= 0) close(fv); if (fi >= 0) close(fi); continue; }
      snprintf(p, sizeof p, "/sys/class/hwmon/%s/in%d_label", e->d_name, i);
      if (read_first_line(p, lab, sizeof lab)) snprintf(lab, sizeof lab, "ch%d", i);
      g_ch[g_nch].fv = fv; g_ch[g_nch].fi = fi;
      snprintf(g_ch[g_nch].label, sizeof g_ch[g_nch].label, "%s", lab);
      snprintf(g_ch[g_nch].dir, sizeof g_ch[g_nch].dir, "/sys/class/hwmon/%s/in%d", e->d_name, i);
      g_nch++;
    }
  }
  closedir(d);
}

static long read_long(int fd) {
  char b[32];
  ssize_t n = pread(fd, b, sizeof b - 1, 0);
  if (n <= 0) return -1;
  b[n] = 0;
  return strtol(b, 0, 10);
}

static void pin(int cpu) {
  if (cpu < 0) return;
  cpu_set_t s;
  CPU_ZERO(&s);
  CPU_SET(cpu, &s);
  pthread_setaffinity_np(pthread_self(), sizeof s, &s);
}

static void *sampler(void *arg) {
  (void)arg;
  pin(g_cpu_samp);
  uint64_t next = now_us();
  uint32_t r = 12345u;
  while (!g_stop) {
    for (int c = 0; c < g_nch; c++) {
      long mv, ma;
      uint64_t t = now_us() - g_t0;
      if (g_fake) {
        r = r * 1664525u + 1013904223u;
        mv = 5000;
        ma = 1000 + (long)(g_nmk > 0 ? 400 : 0) + (long)((r >> 24) % 7);
      } else {
        mv = read_long(g_ch[c].fv);
        ma = read_long(g_ch[c].fi);
      }
      fprintf(g_pw, "%llu,%d,%ld,%ld\n", (unsigned long long)t, c, mv, ma);
    }
    next += (uint64_t)g_period_us;
    uint64_t n = now_us();
    if (next > n) {
      struct timespec ts = {(time_t)((next - n) / 1000000ull), (long)((next - n) % 1000000ull) * 1000L};
      nanosleep(&ts, 0);
    } else {
      next = n; /* fell behind: do not burst */
    }
  }
  return 0;
}

static void choose_cpus(void) {
  cpu_set_t s;
  int first = -1, last = -1;
  if (sched_getaffinity(0, sizeof s, &s)) return;
  for (int i = 0; i < CPU_SETSIZE; i++)
    if (CPU_ISSET(i, &s)) { if (first < 0) first = i; last = i; }
  g_cpu_samp = first;
  g_cpu_work = last != first ? last : -1;
}

int main(int argc, char **argv) {
#ifdef ODCL_TIMING_ONLY
  (void)argc; (void)argv;
  choose_cpus();
  pin(g_cpu_work);
  g_t0 = now_us();
  odcl_timing();
  return 0;
#else
  const char *out = 0;
  long probe_s = 0;
  for (int i = 1; i < argc; i++) {
    if (!strcmp(argv[i], "--out") && i + 1 < argc) out = argv[++i];
    else if (!strcmp(argv[i], "--period-us") && i + 1 < argc) g_period_us = atol(argv[++i]);
    else if (!strcmp(argv[i], "--probe") && i + 1 < argc) probe_s = atol(argv[++i]);
    else if (!strcmp(argv[i], "--fake")) g_fake = 1;
    else if (!strcmp(argv[i], "--echo")) g_echo = 1;
    else { fprintf(stderr, "unknown argument %s\n", argv[i]); return 2; }
  }
  if (!out || g_period_us < 200) { fprintf(stderr, "usage: %s --out <prefix> [--period-us N>=200] [--fake] [--probe S]\n", argv[0]); return 2; }
  char path[600], buf[700];
  if (g_fake) { g_nch = 1; snprintf(g_ch[0].label, sizeof g_ch[0].label, "FAKE"); snprintf(g_ch[0].dir, sizeof g_ch[0].dir, "fake"); }
  else discover();
  if (g_nch == 0) {
    fprintf(stderr, "ERROR: no ina3221 hwmon channel found under /sys/class/hwmon (run './run.sh probe' and send sysinfo.txt)\n");
    return 3;
  }
  snprintf(path, sizeof path, "%s.events.log", out);
  if (access(path, F_OK) == 0) { fprintf(stderr, "ERROR: %s exists — refusing to overwrite\n", path); return 4; }
  g_ev = fopen(path, "w");
  snprintf(path, sizeof path, "%s.power.csv", out);
  g_pw = fopen(path, "w");
  if (!g_ev || !g_pw) { perror("open output"); return 5; }
  static char pwbuf[1 << 20];
  setvbuf(g_pw, pwbuf, _IOFBF, sizeof pwbuf);
  choose_cpus();
  g_t0 = now_us();
  fprintf(g_pw, "#t_us,channel,mV,mA  (clock = CLOCK_MONOTONIC - t0, same as the event log)\n");
  for (int c = 0; c < g_nch; c++) fprintf(g_pw, "#ch,%d,%s,%s\n", c, g_ch[c].label, g_ch[c].dir);
  pthread_t th;
  pthread_create(&th, 0, sampler, 0);
  pin(g_cpu_work);
  snprintf(buf, sizeof buf, "HDRO,odcl_orin,period_us=%ld,channels=%d,fake=%d,cpu_work=%d,cpu_sampler=%d,probe_s=%ld", g_period_us,
           g_nch, g_fake, g_cpu_work, g_cpu_samp, probe_s);
  hal_log(buf);
  for (int c = 0; c < g_nch; c++) { snprintf(buf, sizeof buf, "CH,%d,%s", c, g_ch[c].label); hal_log(buf); }
  if (probe_s > 0) {
    hal_log("PROBE_IDLE_BEGIN");
    hal_delay_ms((uint32_t)probe_s * 1000u);
    hal_marker(0, 1);
    volatile double x = 1.0;
    uint64_t end = now_us() + (uint64_t)probe_s * 1000000ull;
    while (now_us() < end) for (int i = 0; i < 100000; i++) x = x * 1.0000001 + 1e-9;
    hal_marker(0, 0);
    hal_log("PROBE_BUSY_END");
    hal_delay_ms(1000);
  } else {
    hal_delay_ms(5000); /* settle, as on the DUT */
    odcl_session();
    hal_delay_ms(1000);
  }
  g_stop = 1;
  pthread_join(th, 0);
  if (g_mk_lost) { snprintf(buf, sizeof buf, "WARN,marker_buffer_overflow=%d", g_mk_lost); hal_log(buf); }
  hal_log("CLOSED");
  fclose(g_pw);
  fclose(g_ev);
  return 0;
#endif
}
