/* Pilot protocol (registration §3.4 + §7) — platform independent; HAL supplied by includer:
 *   void     hal_marker(int pin_id, int level);   pin_id: ODCL_MK_INFER / DETECT / UPDATE / ADWIN
 *   uint32_t hal_micros(void);
 *   void     hal_delay_ms(uint32_t ms);            must block in vTaskDelay (CPU in WAITI) — IDLE definition
 *   void     hal_light_sleep_ms(uint32_t ms);      timed light-sleep (SLEEP block)
 *   void     hal_log(const char *line);            one CSV line, no newline; flushed before returning
 *
 * Dataset is selected at build time by the model header (ODCL_DATASET_CWRU -> dut/odcl_model_cwru.h, else gas);
 * build with -DODCL_D_IN / -DODCL_C matching the header (checked by a static assert below).
 *
 * Session (one per power cycle):
 *   HDR, ORDER lines, SYNC pulse (all markers high 20 ms)
 *   SLEEP 2 s, IDLE 2 s
 *   warm-up: one full run per strategy (seed 0, rep 0), warmup=1 (excluded from analysis)
 *   100 measured runs (strategy x seed x rep) in a FIXED shuffled order (xorshift32, ODCL_ORDER_SEED);
 *     IDLE 2 s after every ODCL_K_IDLE runs
 *   ADWIN_N blocks: pure ADWIN check on a window of n errors, n in {128, 512, N_HOLD}, 10 reps
 *   IDLE 2 s, SLEEP 2 s, END
 * One run (seed k, strategy s, rep r):
 *   reset head -> [INFER   N_I passes over the N_hold hold-out]            -> acc_pre, error vector
 *              -> [DETECT  PH over the N_hold errors, x N_D passes]
 *              -> [ADWIN   full-window ADWIN over the N_hold errors, x N_A passes]
 *              -> cache window features (unmarked; on a real node they are cached at inference time)
 *              -> [UPDATE  N_U x (reset head + one update)]
 *              -> eval hold-out (unmarked)                              -> acc_post
 * Log line per block:
 *   EV,<strategy>,<seed>,<rep>,<phase>,<t0_us>,<t1_us>,<N>,<acc_pre>,<acc_post>,<warmup>,<extra>
 *   N = number of unit operations in the window (samples for infer/detect/adwin, updates, checks for adwin_n);
 *   extra = mean ADWIN window length at checks (adwin) | window length n (adwin_n) | -1.
 * IDLE_BEGIN / SLEEP_BEGIN lines are sent just before those blocks (the logger measures V_bus during IDLE).
 */
#ifndef ODCL_PILOT_H
#define ODCL_PILOT_H
#include <stdio.h>

#ifdef ODCL_DATASET_CWRU
#include "../dut/odcl_model_cwru.h"
#else
#include "../dut/odcl_model_gas.h"
#endif
#ifndef ODCL_D_IN
#define ODCL_D_IN ODCL_MODEL_D_IN
#endif
#ifndef ODCL_C
#define ODCL_C ODCL_MODEL_C
#endif
#ifndef ODCL_ADWIN_CAP
#define ODCL_ADWIN_CAP ODCL_N_HOLD
#endif
#include "odcl_core.h"
typedef char odcl_dims_match_header[(ODCL_D_IN == ODCL_MODEL_D_IN && ODCL_C == ODCL_MODEL_C) ? 1 : -1];
/* Registration §7: third strategy "replay", ONLY when built with -DODCL_WITH_REPLAY (envs gas3 /
 * cwru3). Without the flag this header preprocesses to exactly the 2-strategy protocol of the pilot. */
#ifdef ODCL_WITH_REPLAY
#ifdef ODCL_DATASET_CWRU
#include "../dut/odcl_buf_cwru.h"
#else
#include "../dut/odcl_buf_gas.h"
#endif
#include "odcl_replay.h"
typedef char odcl_buf_k_matches[(ODCL_BUF_K == ODCL_REPLAY_K) ? 1 : -1];
#ifndef ODCL_N_U_REPLAY   /* updates per UPDATE block, replay */
#define ODCL_N_U_REPLAY 1
#endif
#define ODCL_N_STRATS 3
#endif

#define ODCL_MK_INFER 0
#define ODCL_MK_DETECT 1
#define ODCL_MK_UPDATE 2
#define ODCL_MK_ADWIN 3

#ifndef ODCL_N_REPS
#define ODCL_N_REPS 10
#endif
#ifndef ODCL_N_I          /* hold-out passes per INFER block */
#define ODCL_N_I 1
#endif
#ifndef ODCL_N_D          /* PH passes per DETECT block */
#define ODCL_N_D 200
#endif
#ifndef ODCL_N_A          /* ADWIN passes per ADWIN block */
#define ODCL_N_A 25
#endif
#ifndef ODCL_N_U_HEAD     /* updates per UPDATE block, head-only */
#define ODCL_N_U_HEAD 5
#endif
#ifndef ODCL_N_U_TINYOL   /* updates per UPDATE block, TinyOL */
#define ODCL_N_U_TINYOL 100
#endif
#ifndef ODCL_AN_WORK      /* ADWIN_N block: repeats = ceil(ODCL_AN_WORK / n) checks */
#define ODCL_AN_WORK 500000L
#endif
#ifndef ODCL_K_IDLE       /* IDLE block after every K measured runs */
#define ODCL_K_IDLE 10
#endif
#ifndef ODCL_ORDER_SEED
#define ODCL_ORDER_SEED 0x013528FFu
#endif
#define ODCL_GAP_MS 50     /* markers-low gap between phases (baseline + edge separation) */
#define ODCL_IDLE_MS 2000
#define ODCL_SLEEP_MS 2000
#ifdef ODCL_WITH_REPLAY
#define ODCL_N_RUNS (ODCL_N_STRATS * ODCL_N_SEEDS * ODCL_N_REPS)
#else
#define ODCL_N_RUNS (2 * ODCL_N_SEEDS * ODCL_N_REPS)
#endif

static float odcl_Zw[ODCL_W * ODCL_H2];
static uint8_t odcl_yw[ODCL_W];
static uint8_t odcl_err[ODCL_N_HOLD];
static float odcl_z[ODCL_H2];
static odcl_adwin_t odcl_ad;
static volatile uint32_t odcl_sink; /* defeats dead-code elimination of the detector loops */

static void odcl_log_ev(const char *st, int seed, int rep, const char *ph, uint32_t t0, uint32_t t1, long n,
                       float a0, float a1, int warm, float extra) {
  char buf[192];
  snprintf(buf, sizeof buf, "EV,%s,%d,%d,%s,%lu,%lu,%ld,%.6f,%.6f,%d,%.3f", st, seed, rep, ph, (unsigned long)t0,
           (unsigned long)t1, n, (double)a0, (double)a1, warm, (double)extra);
  hal_log(buf);
}

static odcl_backbone_t odcl_bb(int k) {
  odcl_backbone_t bb = {ODCL_W1[k], ODCL_b1[k], ODCL_W2[k], ODCL_b2[k], ODCL_mu[k], ODCL_sd[k]};
  return bb;
}

static void odcl_head_src(int k, odcl_head_t *h) {
  memcpy(h->W, ODCL_Wh[k], sizeof h->W);
  memcpy(h->b, ODCL_bh[k], sizeof h->b);
}

/* accuracy of head on the hold-out; fills odcl_err when err_out != 0 */
static float odcl_eval_hold(int k, const odcl_head_t *h, int err_out) {
  odcl_backbone_t bb = odcl_bb(k);
  int ok = 0;
  for (int i = 0; i < ODCL_N_HOLD; i++) {
    int j = ODCL_HOLD[k][i];
    odcl_features(&bb, ODCL_B2_X + (size_t)j * ODCL_D_IN, odcl_z);
    int e = odcl_predict(h, odcl_z) != ODCL_B2_Y[j];
    ok += !e;
    if (err_out) odcl_err[i] = (uint8_t)e;
  }
  return (float)ok / (float)ODCL_N_HOLD;
}

/* one ADWIN pass over the hold-out errors; returns alarms; *mean_len = mean window length at checks */
static uint32_t odcl_adwin_pass(float *mean_len) {
  uint32_t alarms = 0, nchk = 0;
  double len = 0;
  odcl_adwin_reset(&odcl_ad);
  for (int i = 0; i < ODCL_N_HOLD; i++) {
    if (mean_len && (odcl_ad.t + 1) % ODCL_ADWIN_CLOCK == 0) { len += odcl_ad.n + 1; nchk++; }
    alarms += (uint32_t)odcl_adwin_update(&odcl_ad, odcl_err[i]);
  }
  if (mean_len) *mean_len = nchk ? (float)(len / nchk) : 0.f;
  return alarms;
}

static void odcl_run_one(int strat, int k, int rep, int warm) {
#ifdef ODCL_WITH_REPLAY
  const char *sn = strat == 0 ? "head_only" : strat == 1 ? "tinyol" : "replay";
#else
  const char *sn = strat == 0 ? "head_only" : "tinyol";
#endif
  odcl_head_t h, hsrc;
  odcl_head_src(k, &hsrc);
  h = hsrc;
  uint32_t t0, t1;
  float acc_pre = 0.f;
  /* ---- INFER */
  hal_marker(ODCL_MK_INFER, 1);
  t0 = hal_micros();
  for (int p = 0; p < ODCL_N_I; p++) acc_pre = odcl_eval_hold(k, &h, 1);
  t1 = hal_micros();
  hal_marker(ODCL_MK_INFER, 0);
  odcl_log_ev(sn, k, rep, "infer", t0, t1, (long)ODCL_N_I * ODCL_N_HOLD, acc_pre, -1.f, warm, -1.f);
  hal_delay_ms(ODCL_GAP_MS);
  /* ---- DETECT (Page-Hinkley) */
  odcl_ph_t ph;
  uint32_t alarms = 0;
  hal_marker(ODCL_MK_DETECT, 1);
  t0 = hal_micros();
  for (int p = 0; p < ODCL_N_D; p++) {
    odcl_ph_reset(&ph);
    for (int i = 0; i < ODCL_N_HOLD; i++) alarms += (uint32_t)odcl_ph_update(&ph, (float)odcl_err[i]);
  }
  t1 = hal_micros();
  hal_marker(ODCL_MK_DETECT, 0);
  odcl_sink = alarms;
  odcl_log_ev(sn, k, rep, "detect", t0, t1, (long)ODCL_N_D * ODCL_N_HOLD, acc_pre, -1.f, warm, -1.f);
  hal_delay_ms(ODCL_GAP_MS);
  /* ---- ADWIN (full window) */
  hal_marker(ODCL_MK_ADWIN, 1);
  t0 = hal_micros();
  for (int p = 0; p < ODCL_N_A; p++) alarms += odcl_adwin_pass(0);
  t1 = hal_micros();
  hal_marker(ODCL_MK_ADWIN, 0);
  odcl_sink = alarms;
  float mlen = 0.f;
  odcl_sink += odcl_adwin_pass(&mlen); /* unmarked: window-length statistic only */
  odcl_log_ev(sn, k, rep, "adwin", t0, t1, (long)ODCL_N_A * ODCL_N_HOLD, acc_pre, -1.f, warm, mlen);
  hal_delay_ms(ODCL_GAP_MS);
  /* ---- cache window features (unmarked) */
  odcl_backbone_t bb = odcl_bb(k);
  for (int i = 0; i < ODCL_W; i++) {
    int j = ODCL_WIN[k][i];
    odcl_features(&bb, ODCL_B2_X + (size_t)j * ODCL_D_IN, odcl_Zw + i * ODCL_H2);
    odcl_yw[i] = ODCL_B2_Y[j];
  }
  /* ---- UPDATE */
#ifdef ODCL_WITH_REPLAY
  const int nu = strat == 0 ? ODCL_N_U_HEAD : strat == 1 ? ODCL_N_U_TINYOL : ODCL_N_U_REPLAY;
#else
  const int nu = strat == 0 ? ODCL_N_U_HEAD : ODCL_N_U_TINYOL;
#endif
  uint32_t rng = 0;
  hal_marker(ODCL_MK_UPDATE, 1);
  t0 = hal_micros();
  for (int u = 0; u < nu; u++) {
    h = hsrc;
    rng = 1u + 1000u * (uint32_t)k + 10u * (uint32_t)rep + (uint32_t)strat; /* same update in every repeat */
    if (strat == 0) odcl_update_head_only(&h, odcl_Zw, odcl_yw, ODCL_W, &rng);
#ifdef ODCL_WITH_REPLAY
    else if (strat == 2) odcl_update_replay(&h, odcl_Zw, odcl_yw, ODCL_W, ODCL_BUFZ[k], ODCL_BUFY[k], ODCL_BUF_K, &rng);
#endif
    else odcl_update_tinyol(&h, odcl_Zw, odcl_yw, ODCL_W, &rng);
  }
  t1 = hal_micros();
  hal_marker(ODCL_MK_UPDATE, 0);
  hal_delay_ms(ODCL_GAP_MS);
  /* ---- post-update accuracy on hold-out (unmarked) */
  float acc_post = odcl_eval_hold(k, &h, 0);
  odcl_log_ev(sn, k, rep, "update", t0, t1, nu, acc_pre, acc_post, warm, -1.f);
  hal_delay_ms(ODCL_GAP_MS);
}

static void odcl_idle(void) {
  hal_log("IDLE_BEGIN");
  uint32_t t0 = hal_micros();
  hal_delay_ms(ODCL_IDLE_MS);
  odcl_log_ev("none", -1, -1, "idle", t0, hal_micros(), 0, -1.f, -1.f, 0, -1.f);
}

static void odcl_sleep(void) {
  hal_log("SLEEP_BEGIN");
  uint32_t t0 = hal_micros();
  hal_light_sleep_ms(ODCL_SLEEP_MS);
  uint32_t t1 = hal_micros();
  odcl_log_ev("none", -1, -1, "sleep", t0, t1, 0, -1.f, -1.f, 0, -1.f);
  hal_delay_ms(ODCL_GAP_MS);
}

/* ADWIN_N: cost of one pure check on a window of n hold-out errors (seed 0 errors, source head) */
static void odcl_adwin_n_blocks(void) {
  const int ns[3] = {128, 512, ODCL_N_HOLD};
  odcl_head_t h;
  odcl_head_src(0, &h);
  odcl_eval_hold(0, &h, 1); /* unmarked: error vector of seed 0 */
  for (int r = 0; r < ODCL_N_REPS; r++)
    for (int q = 0; q < 3; q++) {
      const int n = ns[q] < ODCL_N_HOLD ? ns[q] : ODCL_N_HOLD;
      odcl_adwin_reset(&odcl_ad);
      for (int i = 0; i < n; i++) odcl_adwin_push(&odcl_ad, odcl_err[i]);
      const long reps = (ODCL_AN_WORK + n - 1) / n;
      int up = 0;
      uint32_t acc = 0;
      hal_marker(ODCL_MK_ADWIN, 1);
      uint32_t t0 = hal_micros();
      for (long i = 0; i < reps; i++) acc += (uint32_t)odcl_adwin_check(&odcl_ad, &up);
      uint32_t t1 = hal_micros();
      hal_marker(ODCL_MK_ADWIN, 0);
      odcl_sink = acc;
      odcl_log_ev("none", 0, r, "adwin_n", t0, t1, reps, -1.f, -1.f, 0, (float)n);
      hal_delay_ms(ODCL_GAP_MS);
    }
}

/* fixed shuffled order of the measured runs: idx = (strat * N_SEEDS + seed) * N_REPS + rep */
static void odcl_order(uint16_t *ord) {
  uint32_t s = ODCL_ORDER_SEED;
  for (int i = 0; i < ODCL_N_RUNS; i++) ord[i] = (uint16_t)i;
  for (int i = ODCL_N_RUNS - 1; i > 0; i--) {
    int j = (int)(odcl_xs32(&s) % (uint32_t)(i + 1));
    uint16_t t = ord[i]; ord[i] = ord[j]; ord[j] = t;
  }
}

static inline void odcl_session(void) {
  char buf[200];
  snprintf(buf, sizeof buf,
           "HDR,odcl_pilot,dataset=%s,model=%s,n_hold=%d,reps=%d,N_I=%d,N_D=%d,N_A=%d,N_U_head=%d,N_U_tinyol=%d,"
           "AN_WORK=%ld,K_IDLE=%d,order_seed=%lu",
           ODCL_DATASET, ODCL_MODEL_HASH, ODCL_N_HOLD, ODCL_N_REPS, ODCL_N_I, ODCL_N_D, ODCL_N_A, ODCL_N_U_HEAD,
           ODCL_N_U_TINYOL, (long)ODCL_AN_WORK, ODCL_K_IDLE, (unsigned long)ODCL_ORDER_SEED);
  hal_log(buf);
#ifdef ODCL_WITH_REPLAY
  snprintf(buf, sizeof buf, "HDR3,odcl_replay,n_strats=%d,N_U_replay=%d,buf=%s,buf_for_model=%s,n_runs=%d", ODCL_N_STRATS,
           ODCL_N_U_REPLAY, ODCL_BUF_HASH, ODCL_BUF_FOR_MODEL, ODCL_N_RUNS);
  hal_log(buf);
#endif
  static uint16_t ord[ODCL_N_RUNS];
  odcl_order(ord);
  for (int i = 0; i < ODCL_N_RUNS; i++) {
    int x = ord[i];
    snprintf(buf, sizeof buf, "ORDER,%d,%d,%d,%d", i, x / (ODCL_N_SEEDS * ODCL_N_REPS), (x / ODCL_N_REPS) % ODCL_N_SEEDS,
             x % ODCL_N_REPS);
    hal_log(buf);
  }
  /* sync pulse: all markers high 20 ms */
  for (int m = 0; m < 4; m++) hal_marker(m, 1);
  uint32_t ts = hal_micros();
  hal_delay_ms(20);
  for (int m = 0; m < 4; m++) hal_marker(m, 0);
  snprintf(buf, sizeof buf, "SYNC,%lu", (unsigned long)ts);
  hal_log(buf);
  hal_delay_ms(ODCL_GAP_MS);
  odcl_sleep();
  odcl_idle();
#ifdef ODCL_WITH_REPLAY
  for (int s = 0; s < ODCL_N_STRATS; s++) odcl_run_one(s, 0, 0, 1); /* warm-up, excluded */
#else
  for (int s = 0; s < 2; s++) odcl_run_one(s, 0, 0, 1); /* warm-up, excluded */
#endif
  for (int i = 0; i < ODCL_N_RUNS; i++) {
    int x = ord[i];
    odcl_run_one(x / (ODCL_N_SEEDS * ODCL_N_REPS), (x / ODCL_N_REPS) % ODCL_N_SEEDS, x % ODCL_N_REPS, 0);
    if ((i + 1) % ODCL_K_IDLE == 0) odcl_idle();
  }
  odcl_adwin_n_blocks();
  odcl_idle();
  odcl_sleep();
  hal_log("END");
}

/* Timing mode (USB powered, NO energy / accuracy use): duration of one unit of each block -> smallest N such
 * that every block lasts >= 100 ms (registration §7 rule, declared before timing). Prints TIMING lines + flags. */
static inline void odcl_timing(void) {
  char buf[200];
  odcl_head_t h, hsrc;
  uint32_t t0, t1, us[6];
  odcl_head_src(0, &hsrc);
  h = hsrc;
  hal_log("HDR,odcl_timing,dataset=" ODCL_DATASET ",model=" ODCL_MODEL_HASH);
  t0 = hal_micros(); odcl_eval_hold(0, &h, 1); us[0] = hal_micros() - t0;            /* 1 INFER pass */
  odcl_ph_t ph;
  uint32_t a = 0;
  t0 = hal_micros();
  for (int p = 0; p < 10; p++) { odcl_ph_reset(&ph); for (int i = 0; i < ODCL_N_HOLD; i++) a += (uint32_t)odcl_ph_update(&ph, (float)odcl_err[i]); }
  us[1] = (hal_micros() - t0) / 10;                                                    /* 1 PH pass */
  t0 = hal_micros(); for (int p = 0; p < 3; p++) a += odcl_adwin_pass(0); us[2] = (hal_micros() - t0) / 3; /* 1 ADWIN pass */
  odcl_backbone_t bb = odcl_bb(0);
  for (int i = 0; i < ODCL_W; i++) {
    int j = ODCL_WIN[0][i];
    odcl_features(&bb, ODCL_B2_X + (size_t)j * ODCL_D_IN, odcl_Zw + i * ODCL_H2);
    odcl_yw[i] = ODCL_B2_Y[j];
  }
  for (int s = 0; s < 2; s++) {
    t0 = hal_micros();
    for (int u = 0; u < 5; u++) {
      uint32_t rng = 1u + (uint32_t)s;
      h = hsrc;
      if (s == 0) odcl_update_head_only(&h, odcl_Zw, odcl_yw, ODCL_W, &rng);
      else odcl_update_tinyol(&h, odcl_Zw, odcl_yw, ODCL_W, &rng);
    }
    us[3 + s] = (hal_micros() - t0) / 5;                                               /* 1 update */
  }
  odcl_adwin_reset(&odcl_ad);
  for (int i = 0; i < ODCL_N_HOLD; i++) odcl_adwin_push(&odcl_ad, odcl_err[i]);
  int up;
  t0 = hal_micros();
  for (int i = 0; i < 50; i++) a += (uint32_t)odcl_adwin_check(&odcl_ad, &up);
  t1 = hal_micros();
  us[5] = (t1 - t0) / 50;                                                              /* 1 check at N_HOLD */
  odcl_sink = a;
  const char *nm[6] = {"infer_pass", "ph_pass", "adwin_pass", "update_head_only", "update_tinyol", "adwin_check_nhold"};
  long N[6];
  for (int i = 0; i < 6; i++) {
    N[i] = us[i] ? (100000L + (long)us[i] - 1) / (long)us[i] : 1;
    if (N[i] < 1) N[i] = 1;
    snprintf(buf, sizeof buf, "TIMING,%s,%lu,%ld", nm[i], (unsigned long)us[i], N[i]);
    hal_log(buf);
  }
  /* ADWIN_N: repeats = ceil(AN_WORK / n) must give >= 100 ms at the smallest n (128); check cost ~ a + b n */
  long an_work = N[5] * (long)ODCL_N_HOLD;
  snprintf(buf, sizeof buf, "FLAGS,-DODCL_N_I=%ld -DODCL_N_D=%ld -DODCL_N_A=%ld -DODCL_N_U_HEAD=%ld -DODCL_N_U_TINYOL=%ld "
           "-DODCL_AN_WORK=%ldL", N[0], N[1], N[2], N[3], N[4], an_work);
  hal_log(buf);
#ifdef ODCL_WITH_REPLAY
  t0 = hal_micros();
  for (int u = 0; u < 5; u++) {
    uint32_t rng = 3u;
    h = hsrc;
    odcl_update_replay(&h, odcl_Zw, odcl_yw, ODCL_W, ODCL_BUFZ[0], ODCL_BUFY[0], ODCL_BUF_K, &rng);
  }
  uint32_t ur = (hal_micros() - t0) / 5;
  snprintf(buf, sizeof buf, "TIMING,update_replay,%lu,%ld", (unsigned long)ur, ur ? (100000L + (long)ur - 1) / (long)ur : 1L);
  hal_log(buf);
#endif
  hal_log("END");
}
#endif
