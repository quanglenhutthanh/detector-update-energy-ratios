// DIAGNOSTIC ONLY. Checks the 4-wire INA219 hookup without a multimeter. Output on USB-CDC (native USB port).
//   PULL,gpio8=<0|1>,gpio9=<0|1>   pins set to INPUT_PULLDOWN: 1 = an external pull-up is present on that wire,
//                                  i.e. the INA219 module is powered AND that wire reaches it (module has 10k pull-ups)
//   SCAN,sda=<pin>,scl=<pin>,found=<list of 7-bit addresses or none>   (expected: 0x40)
#include <Arduino.h>
#include <Wire.h>

static void scan(int sda, int scl) {
  Wire.begin(sda, scl, 100000);
  String found;
  for (uint8_t a = 0x08; a < 0x78; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      char b[8];
      snprintf(b, sizeof b, "0x%02X ", a);
      found += b;
    }
  }
  Wire.end();
  Serial.printf("SCAN,sda=%d,scl=%d,found=%s\n", sda, scl, found.length() ? found.c_str() : "none");
}

void setup() { Serial.begin(115200); }

void loop() {
  pinMode(8, INPUT_PULLDOWN);
  pinMode(9, INPUT_PULLDOWN);
  delay(20);
  Serial.printf("PULL,gpio8=%d,gpio9=%d\n", digitalRead(8), digitalRead(9));
  scan(8, 9);
  scan(9, 8);
  Serial.println("---");
  delay(1500);
}
