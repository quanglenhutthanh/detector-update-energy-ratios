"""Orin — choose the block duration and the sampler period from the sensor probe, by a FIXED rule
(registration §7, Orin tier): u = median interval between value changes of the primary power channel (label containing
VDD_IN, else channel 0) during the probe;
    TARGET_MS = clamp(ceil(100 * u_ms), 1000, 4000)      (>= 100 distinct sensor updates per marked block)
    PERIOD_US = clamp(u_us / 2, 1000, 10000)             (read twice per sensor update, 100 Hz .. 1 kHz)
If fewer than 10 value changes are seen: TARGET_MS = 1000, PERIOD_US = 5000 (and the fact is recorded).
usage: python3 auto_params.py <probe prefix> <out file>     (stdlib only)"""
import math
import os
import statistics
import sys


def main(prefix, out):
    labels, rows = {}, {}
    for ln in open(prefix + ".power.csv"):
        if ln.startswith("#ch,"):
            p = ln.strip().split(",")
            labels[int(p[1])] = p[2]
        elif not ln.startswith("#"):
            t, c, mv, ma = ln.strip().split(",")
            rows.setdefault(int(c), []).append((int(t), mv, ma))
    prim = next((c for c, l in sorted(labels.items()) if "VDD_IN" in l.upper()), min(rows))
    r = rows[prim]
    chg = [r[i][0] for i in range(1, len(r)) if r[i][1:] != r[i - 1][1:]]
    d = [b - a for a, b in zip(chg, chg[1:])]
    if len(d) >= 10:
        u = statistics.median(d)
        target = min(4000, max(1000, math.ceil(100 * u / 1000.0)))
        period = int(min(10000, max(1000, u / 2)))
        note = "rule"
    else:
        u, target, period, note = -1, 1000, 5000, "fallback_few_changes"
    if os.environ.get("ODCL_TEST_TARGET_MS"):  # off-device tests only; recorded
        target, note = int(os.environ["ODCL_TEST_TARGET_MS"]), note + "+TEST_OVERRIDE"
    with open(out, "w") as f:
        f.write(f"TARGET_MS={target}\nPERIOD_US={period}\nPRIMARY_CHANNEL={prim}\nPRIMARY_LABEL={labels.get(prim, '?')}\n"
                f"SENSOR_UPDATE_US={u}\nN_CHANGES={len(chg)}\nRULE={note}\n")
    print(open(out).read())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
