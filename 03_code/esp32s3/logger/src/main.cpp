// Pilot — LOGGER firmware (second ESP32-S3-WROOM-1-N16R8, Arduino core, USB-CDC). One clock for everything:
//   S,<t_us>,<shunt_raw>            INA219 shunt sample, mode 101 (shunt only, continuous, 12-bit 532 us);
//                                   t = time of the read (merge_logs.py shifts by -T_conv/2)
//   V,<t_us>,<bus_raw>              bus-voltage sample (raw register), only during a V_bus window
//   B,<t_us>,<mode>                 INA219 mode change (5 = shunt only, 6 = bus only)
//   M,<t_us>,<mask>                 marker edge (ISR timestamp; bit0 INFER, bit1 DETECT, bit2 UPDATE, bit3 ADWIN)
//   D,<t_us>,<DUT line>             DUT event line received on UART1 (timestamp = end of line)
//   T,<t_us>,<n>,<gap>,<fast>,<ovf> cumulative sample statistics, every second: samples, intervals > 1.5 T_conv
//                                   (missed conversions), intervals < 0.5 T_conv (possible duplicate reads),
//                                   marker ring overflows
// V_bus is measured for ~250 ms at boot and right after each DUT "IDLE_BEGIN" line (mode 110, bus 12-bit),
// i.e. outside every marked window; merge_logs.py interpolates V_bus in time for P = V_bus * I.
// Sampling: poll CNVR (bus register bit 1) — build with -DODCL_LOGGER_TIMED to read on a timer instead if CNVR
// turns out not to be set in shunt-only mode (check on hardware: T lines, gap counter).
//
// Wiring (see ../README.md): INA219 VIN+ <- supply 5 V, VIN- -> DUT 5V pin; GND common.
// INA219 SDA/SCL -> GPIO8/9. DUT GPIO4/5/6/7 -> logger GPIO4/5/6/7. DUT GPIO17 (TX) -> logger GPIO18 (RX).
#include <Arduino.h>
#include <Wire.h>

static const uint8_t INA_ADDR = 0x40;
static const int PIN_SDA = 8, PIN_SCL = 9;
static const int PIN_MK[4] = {4, 5, 6, 7};
static const int PIN_RX = 18, PIN_TX = 17;
static const uint32_t T_CONV_US = 532;  // shunt ADC 12-bit
static const uint32_t VBUS_WINDOW_US = 250000;

// CONFIG: BRNG=0 (16 V) | PG=01 (/2, ±80 mV -> 800 mA @ 0.1 Ω) | BADC=0011 (12-bit 532 us) | SADC=0011 | MODE
static const uint16_t CFG_BASE = (0 << 13) | (1 << 11) | (0x3 << 7) | (0x3 << 3);
static const uint16_t CFG_SHUNT = CFG_BASE | 0x5;  // mode 101: shunt voltage, continuous  (0x099D)
static const uint16_t CFG_BUS = CFG_BASE | 0x6;    // mode 110: bus voltage, continuous    (0x099E)

static void inaWrite(uint8_t reg, uint16_t v) {
  Wire.beginTransmission(INA_ADDR);
  Wire.write(reg);
  Wire.write(v >> 8);
  Wire.write(v & 0xFF);
  Wire.endTransmission();
}
static uint16_t inaRead(uint8_t reg) {
  Wire.beginTransmission(INA_ADDR);
  Wire.write(reg);
  Wire.endTransmission(false);
  Wire.requestFrom((int)INA_ADDR, 2);
  uint16_t v = (uint16_t)Wire.read() << 8;
  v |= Wire.read();
  return v;
}

// ---- marker edges: ISR -> ring buffer
struct Edge { uint32_t t; uint8_t m; };
static volatile Edge ring[256];
static volatile uint8_t head = 0, tail = 0;
static volatile uint32_t ring_ovf = 0;
static void IRAM_ATTR onEdge() {
  uint8_t m = 0;
  for (int i = 0; i < 4; i++) m |= (digitalRead(PIN_MK[i]) ? 1 : 0) << i;
  uint8_t h = head;
  if ((uint8_t)(h + 1) == tail) { ring_ovf++; return; }
  ring[h].t = micros();
  ring[h].m = m;
  head = (uint8_t)(h + 1);
}

static char dutLine[220];
static int dutLen = 0;
static int mode = 5;
static uint32_t vbus_until = 0, last_s = 0, last_stat = 0, last_timed = 0;
static uint32_t n_s = 0, n_gap = 0, n_fast = 0;

static void setMode(int m) {
  inaWrite(0x00, m == 5 ? CFG_SHUNT : CFG_BUS);
  mode = m;
  last_s = 0;
  Serial.printf("B,%lu,%d\n", (unsigned long)micros(), m);
}

static void startVbus() {
  setMode(6);
  vbus_until = micros() + VBUS_WINDOW_US;
}

void setup() {
  Serial.begin(2000000);  // USB-CDC: baud ignored
  Serial1.begin(921600, SERIAL_8N1, PIN_RX, PIN_TX);
  Serial1.setRxBufferSize(4096);
  Wire.begin(PIN_SDA, PIN_SCL, 400000);
  inaWrite(0x00, 0x8000);  // reset
  delay(5);
  for (int i = 0; i < 4; i++) {
    pinMode(PIN_MK[i], INPUT);
    attachInterrupt(digitalPinToInterrupt(PIN_MK[i]), onEdge, CHANGE);
  }
  delay(2000);  // give the host time to open the port
  Serial.printf("HDR,odcl_logger,cfg_shunt=0x%04X,cfg_bus=0x%04X,rshunt_ohm=0.1,sadc=12bit,tconv_us=%lu,pga=2,"
#ifdef ODCL_LOGGER_TIMED
                "sampling=timed,"
#else
                "sampling=cnvr,"
#endif
                "markers=4/5/6/7\n",
                CFG_SHUNT, CFG_BUS, (unsigned long)T_CONV_US);
  startVbus();  // V_bus before the session
}

static void sample(uint32_t t, int16_t sh) {
  if (last_s) {
    uint32_t d = t - last_s;
    if (d > T_CONV_US * 3 / 2) n_gap++;
    if (d < T_CONV_US / 2) n_fast++;
  }
  last_s = t;
  n_s++;
  Serial.printf("S,%lu,%d\n", (unsigned long)t, sh);
}

void loop() {
  uint32_t now = micros();
  // 1) INA219
  if (mode == 6) {
    uint16_t bus = inaRead(0x02);
    if (bus & 0x02) {
      Serial.printf("V,%lu,%u\n", (unsigned long)micros(), bus);
      inaRead(0x03);  // clear CNVR
    }
    if ((int32_t)(micros() - vbus_until) >= 0) setMode(5);
  } else {
#ifdef ODCL_LOGGER_TIMED
    if (now - last_timed >= T_CONV_US) {
      last_timed += T_CONV_US;
      if (now - last_timed > 4 * T_CONV_US) last_timed = now;
      sample(micros(), (int16_t)inaRead(0x01));
    }
#else
    uint16_t bus = inaRead(0x02);  // CNVR = bit 1 of the bus register
    if (bus & 0x02) {
      uint32_t t = micros();
      int16_t sh = (int16_t)inaRead(0x01);
      inaRead(0x03);  // clear CNVR (power register read)
      sample(t, sh);
    }
#endif
  }
  // 2) marker edges
  while (tail != head) {
    Edge e = {ring[tail].t, ring[tail].m};
    tail = (uint8_t)(tail + 1);
    Serial.printf("M,%lu,%u\n", (unsigned long)e.t, e.m);
  }
  // 3) DUT log lines
  while (Serial1.available()) {
    char c = (char)Serial1.read();
    if (c == '\n' || dutLen >= (int)sizeof(dutLine) - 1) {
      dutLine[dutLen] = 0;
      if (dutLen && dutLine[dutLen - 1] == '\r') dutLine[dutLen - 1] = 0;
      Serial.printf("D,%lu,%s\n", (unsigned long)micros(), dutLine);
      if (strcmp(dutLine, "IDLE_BEGIN") == 0) startVbus();
      dutLen = 0;
    } else {
      dutLine[dutLen++] = c;
    }
  }
  // 4) statistics
  if (now - last_stat >= 1000000) {
    last_stat = now;
    Serial.printf("T,%lu,%lu,%lu,%lu,%lu\n", (unsigned long)now, (unsigned long)n_s, (unsigned long)n_gap,
                  (unsigned long)n_fast, (unsigned long)ring_ovf);
  }
}
