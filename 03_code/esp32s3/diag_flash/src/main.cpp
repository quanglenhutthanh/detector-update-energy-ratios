// DIAGNOSTIC ONLY (timing over USB; no energy, not the measurement firmware). See ../odcl_flashdiag.h.
// Same chip settings as dut/src/main.cpp: 240 MHz, WiFi off, BT off, -O2, qio_opi, no PSRAM use.
// Output: Serial (UART0 -> USB-UART bridge port, 115200). The whole test repeats every 20 s, so the monitor
// can be opened at any time; copy one complete block HDR ... END.
#include <Arduino.h>
#include <WiFi.h>
#include "esp_bt.h"
#include "sdkconfig.h"

extern "C" {
uint32_t hal_micros(void) { return (uint32_t)micros(); }
void hal_log(const char *line) {
  Serial.println(line);
  Serial.flush();
}
}

#include "odcl_flashdiag.h"

void setup() {
  setCpuFrequencyMhz(240);
  WiFi.mode(WIFI_OFF);
  btStop();
  Serial.begin(115200);
  delay(3000);
}

void loop() {
  char buf[160];
#if defined(__OPTIMIZE_SIZE__)
  const char *opt = "Os";
#elif defined(__OPTIMIZE__)
  const char *opt = "O2";
#else
  const char *opt = "O0";
#endif
  snprintf(buf, sizeof buf, "DIAG,cpu_mhz=%lu,opt=%s,dcache_bytes=%d,dcache_ways=%d,dcache_line=%d,icache_bytes=%d",
           (unsigned long)getCpuFrequencyMhz(), opt,
#ifdef CONFIG_ESP32S3_DATA_CACHE_SIZE
           (int)CONFIG_ESP32S3_DATA_CACHE_SIZE,
#else
           -1,
#endif
#ifdef CONFIG_ESP32S3_DCACHE_ASSOCIATED_WAYS
           (int)CONFIG_ESP32S3_DCACHE_ASSOCIATED_WAYS,
#else
           -1,
#endif
#ifdef CONFIG_ESP32S3_DATA_CACHE_LINE_SIZE
           (int)CONFIG_ESP32S3_DATA_CACHE_LINE_SIZE,
#else
           -1,
#endif
#ifdef CONFIG_ESP32S3_INSTRUCTION_CACHE_SIZE
           (int)CONFIG_ESP32S3_INSTRUCTION_CACHE_SIZE
#else
           -1
#endif
  );
  hal_log(buf);
  odcl_flashdiag();
  delay(20000);
}
