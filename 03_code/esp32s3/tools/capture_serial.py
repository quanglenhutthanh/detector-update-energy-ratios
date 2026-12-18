"""Capture the logger's USB-CDC stream to a raw log file (needs `pip install pyserial`).

usage: python3 capture_serial.py <serial port> ../../../05_measurements/esp32s3_sessions/raw_logger.log
Stops after the DUT 'END' line (or Ctrl-C). Writes a sidecar .meta.json (port, start time, host).
"""
import json
import os
import socket
import sys
import time

import serial  # pyserial


def main(port, out):
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    meta = dict(port=port, start_unix=time.time(), host=socket.gethostname(), tool="capture_serial.py")
    n = 0
    with serial.Serial(port, 2000000, timeout=1) as s, open(out, "w") as f:
        try:
            while True:
                line = s.readline().decode("ascii", "replace").rstrip("\r\n")
                if not line:
                    continue
                f.write(line + "\n")
                n += 1
                if line.startswith("D,") and line.endswith(",END"):
                    break
        except KeyboardInterrupt:
            pass
    meta.update(end_unix=time.time(), lines=n)
    json.dump(meta, open(out + ".meta.json", "w"), indent=2)
    print(f"captured {n} lines -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
