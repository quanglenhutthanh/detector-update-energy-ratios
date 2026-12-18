"""Orin — summary of a sensor probe (./run.sh probe). stdlib only.
Reports, per INA3221 channel: read rate, how often the reported value actually changes (the sensor's real update
interval), idle vs busy power and their noise. These numbers decide the block duration and sampler period."""
import statistics
import sys


def main(prefix):
    labels, rows = {}, {}
    for ln in open(prefix + ".power.csv"):
        if ln.startswith("#ch,"):
            p = ln.strip().split(",")
            labels[int(p[1])] = p[2]
        elif not ln.startswith("#"):
            t, c, mv, ma = ln.strip().split(",")
            rows.setdefault(int(c), []).append((int(t), int(mv), int(ma)))
    busy = [int(ln.split(",")[1]) for ln in open(prefix + ".events.log") if ln.startswith("M,")]
    b0, b1 = (busy[0], busy[1]) if len(busy) >= 2 else (None, None)
    print("busy window (us):", b0, b1)
    for c, r in sorted(rows.items()):
        ts = [x[0] for x in r]
        dt = [b - a for a, b in zip(ts, ts[1:])]
        chg = [ts[i] for i in range(1, len(r)) if (r[i][1], r[i][2]) != (r[i - 1][1], r[i - 1][2])]
        dchg = [b - a for a, b in zip(chg, chg[1:])]
        pw = lambda lo, hi: [x[1] * x[2] / 1000.0 for x in r if lo <= x[0] < hi]  # mW
        idle = pw(1_000_000, b0 - 200_000) if b0 else pw(0, 10 ** 18)
        act = pw(b0 + 500_000, b1 - 200_000) if b0 else []
        print(f"channel {c} [{labels.get(c, '?')}]: {len(r)} reads, read period median {statistics.median(dt):.0f} us, max {max(dt)} us")
        if dchg:
            print(f"   value changes: {len(chg)}; interval between changes: median {statistics.median(dchg):.0f} us, "
                  f"min {min(dchg)} us  <- real sensor update interval (upper bound if the value is steady)")
        if idle:
            print(f"   idle  : mean {statistics.mean(idle):.1f} mW, sd {statistics.pstdev(idle):.1f} mW, n {len(idle)}")
        if act:
            print(f"   busy  : mean {statistics.mean(act):.1f} mW, sd {statistics.pstdev(act):.1f} mW, n {len(act)} "
                  f"-> busy - idle = {statistics.mean(act) - statistics.mean(idle):.1f} mW")


if __name__ == "__main__":
    main(sys.argv[1])
