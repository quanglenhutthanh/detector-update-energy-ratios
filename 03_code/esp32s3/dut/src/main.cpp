// Pilot — DUT firmware (ESP32-S3-WROOM-1-N16R8 on a DevKitC-1-style board, Arduino core).
// Gas batch 1 -> 2 (env gas) or CWRU load 0 -> 3 (env cwru); head-only vs TinyOL; GPIO markers around
// INFER / DETECT(PH) / UPDATE / ADWIN. Event log goes out on UART1 TX (GPIO17) to the logger board, which
// timestamps it on the same clock as the INA219 samples. Serial (UART0 -> USB-UART bridge) mirrors the log
// for debugging. During energy measurement the DUT USB is UNPLUGGED (VBUS would bypass the shunt).
// PSRAM (octal, GPIO35-37) is not used: no -DBOARD_HAS_PSRAM, every buffer is static in internal RAM; the
// DIAG line reports what the core did. Env *_timing: USB powered, prints block durations only (no energy).
#include <Arduino.h>
#include <WiFi.h>
#include "esp_bt.h"
#include "esp_heap_caps.h"
#include "esp_pm.h"
#include "esp_sleep.h"
#include "soc/soc.h"

// Registration §7: the CWRU build overflowed the default 8 KB loopTask stack in odcl_session()
// ("Stack canary watchpoint triggered (loopTask)", reboot loop at the first measured run): the 10-class head
// makes the stack locals (heads, gradient buffer) larger than in the Gas build. Give the CWRU build a 16 KB
// loopTask stack. Memory only: no change to the computation, its timing or the marked windows. The Gas build
// is deliberately left untouched (it is the firmware of the 2-strategy Gas sessions).
// Registration §7: the 3-strategy builds (-DODCL_WITH_REPLAY, envs gas3 / cwru3) also get 16 KB
// (replay adds a second gradient buffer + index arrays on the stack). The 2-strategy Gas build is unchanged.
#if defined(ODCL_DATASET_CWRU) || defined(ODCL_WITH_REPLAY)
#ifndef SET_LOOP_TASK_STACK_SIZE
#error "Arduino core without SET_LOOP_TASK_STACK_SIZE: cannot enlarge the loopTask stack for the CWRU build"
#endif
SET_LOOP_TASK_STACK_SIZE(16 * 1024);
#endif

static const int PIN_MK[4] = {4, 5, 6, 7};  // INFER, DETECT, UPDATE, ADWIN -> logger GPIO 4/5/6/7 (not 35-37)
static const int PIN_LOG_TX = 17;            // -> logger RX (GPIO18)
static const int PIN_LOG_RX = 16;            // unused

extern "C" {
void hal_marker(int id, int level) { digitalWrite(PIN_MK[id], level ? HIGH : LOW); }
uint32_t hal_micros(void) { return (uint32_t)micros(); }
void hal_delay_ms(uint32_t ms) { delay(ms); }  // Arduino delay() = vTaskDelay -> idle task WAITI (IDLE definition)
void hal_log(const char *line) {
  Serial1.println(line);
  Serial1.flush();  // keep UART activity out of the marked windows
  Serial.println(line);
  Serial.flush();
}
void hal_light_sleep_ms(uint32_t ms) {
  esp_sleep_enable_timer_wakeup((uint64_t)ms * 1000ULL);
  esp_light_sleep_start();
}
}

#include "odcl_pilot.h"

static bool in_psram(const void *p) {
  uintptr_t a = (uintptr_t)p;
  return a >= SOC_EXTRAM_DATA_LOW && a < SOC_EXTRAM_DATA_HIGH;
}

static void diag(void) {
  char buf[256];
  esp_pm_config_esp32s3_t pm;
  esp_err_t pm_err = esp_pm_get_configuration(&pm);
  bool any_psram = in_psram(odcl_Zw) || in_psram(odcl_err) || in_psram(&odcl_ad) || in_psram(ODCL_B2_X);
#if defined(__OPTIMIZE_SIZE__)
  const char *opt = "Os";
#elif defined(__OPTIMIZE__)
  const char *opt = "O2";
#else
  const char *opt = "O0";
#endif
  snprintf(buf, sizeof buf,
           "DIAG,cpu_mhz=%lu,psram_found=%d,spiram_total=%u,internal_free=%u,internal_largest=%u,"
           "pm_get_config=%d,pm_max_mhz=%d,pm_min_mhz=%d,buffers_in_psram=%d,opt=%s,wifi=off,bt=off,markers=4/5/6/7",
           (unsigned long)getCpuFrequencyMhz(), (int)psramFound(),
           (unsigned)heap_caps_get_total_size(MALLOC_CAP_SPIRAM), (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL), (int)pm_err,
           pm_err == ESP_OK ? pm.max_freq_mhz : -1, pm_err == ESP_OK ? pm.min_freq_mhz : -1, (int)any_psram, opt);
  hal_log(buf);
}

void setup() {
  setCpuFrequencyMhz(240);
  WiFi.mode(WIFI_OFF);
  btStop();
  for (int i = 0; i < 4; i++) {
    pinMode(PIN_MK[i], OUTPUT);
    digitalWrite(PIN_MK[i], LOW);
  }
  Serial.begin(115200);
  Serial1.begin(921600, SERIAL_8N1, PIN_LOG_RX, PIN_LOG_TX);
  delay(5000);  // let the logger arm and the supply settle
  diag();
#ifdef ODCL_TIMING_ONLY
  odcl_timing();
#else
  odcl_session();
#endif
}

void loop() { delay(1000); }
