"""Orin — structural check of one session (stdlib only; NO energy is computed here).
usage: python3 check_orin_session.py <out prefix> <gas|cwru>
VALID (structure) = exactly one HDR,odcl_pilot / HDR3 / SYNC / END, 150 ORDER, 661 EV, marker edges match the EV
blocks, no marker-buffer overflow, power log present for the whole session. Sensor-quality numbers (sampling gaps,
number of distinct sensor updates per block) are REPORTED; their acceptance thresholds are not fixed here."""
import bisect
import collections
import csv
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BIT = {"infer": 0, "detect": 1, "update": 2, "adwin": 3, "adwin_n": 3}


def main(prefix, ds):
    kinds = collections.Counter()
    ev, mk, hdr = [], [], {}
    for ln in open(prefix + ".events.log", errors="replace"):
        p = ln.rstrip("\n").split(",")
        if p[0] == "M":
            mk.append((int(p[1]), int(p[2]), int(p[3])))
        elif p[0] == "D" and len(p) > 2:
            kinds[p[2]] += 1
            if p[2] in ("HDR", "HDR3", "HDRO"):
                hdr[p[2]] = ",".join(p[2:])
            if p[2] == "EV" and len(p) > 13:
                ev.append(dict(st=p[3], seed=int(p[4]), rep=int(p[5]), ph=p[6], t0=int(p[7]), t1=int(p[8]), N=int(p[9]),
                               a0=float(p[10]), a1=float(p[11]), warm=int(p[12])))
    for k in ("HDRO", "HDR", "HDR3"):
        print(hdr.get(k, k + " MISSING"))
    print("line kinds:", dict(kinds))
    mn = {}
    for e in ev:
        if e["ph"] in ("idle", "sleep"):
            continue
        key = "update_" + e["st"] if e["ph"] == "update" else e["ph"]
        d = (e["t1"] - e["t0"]) / 1000.0
        mn.setdefault(key, []).append(d)
    for k in sorted(mn):
        print(f"  {k:18s} n={len(mn[k]):3d} min={min(mn[k]):9.2f} ms  median={statistics.median(mn[k]):9.2f} ms")
    shortest = min(min(v) for v in mn.values()) if mn else 0.0
    rise = collections.Counter(i for _, i, lv in mk if lv == 1)
    cnt = collections.Counter(BIT[e["ph"]] for e in ev if e["ph"] in BIT)
    exp = {b: cnt[b] + 1 for b in range(4)}  # + sync pulse
    print("marker rising edges:", dict(sorted(rise.items())), "| expected (EV + sync):", exp, "| match:", dict(rise) == exp)
    # power log
    labels, t_by, chg_by = {}, collections.defaultdict(list), collections.defaultdict(list)
    last = {}
    with open(prefix + ".power.csv") as f:
        for ln in f:
            if ln.startswith("#ch,"):
                p = ln.strip().split(",")
                labels[int(p[1])] = p[2]
            elif not ln.startswith("#"):
                t, c, mv, ma = ln.strip().split(",")
                c = int(c)
                t_by[c].append(int(t))
                if last.get(c) != (mv, ma):
                    chg_by[c].append(int(t))
                    last[c] = (mv, ma)
    t_end = max((e["t1"] for e in ev), default=0)
    power_ok = bool(t_by)
    for c in sorted(t_by):
        ts = t_by[c]
        dt = [b - a for a, b in zip(ts, ts[1:])]
        blocks = [(e["t0"], e["t1"]) for e in ev if e["ph"] in BIT]
        upd = [bisect.bisect_left(chg_by[c], b) - bisect.bisect_left(chg_by[c], a) for a, b in blocks]
        smp = [bisect.bisect_left(ts, b) - bisect.bisect_left(ts, a) for a, b in blocks]
        covers = ts[0] < (ev[0]["t0"] if ev else 0) and ts[-1] >= t_end
        power_ok &= covers
        print(f"power channel {c} [{labels.get(c, '?')}]: {len(ts)} reads, period median {statistics.median(dt):.0f} us, "
              f"max gap {max(dt)} us, covers session: {covers}; per marked block: reads min {min(smp) if smp else 0}, "
              f"distinct sensor updates min {min(upd) if upd else 0} / median {statistics.median(upd) if upd else 0}")
    # accuracy vs the host expectation (same float32 core; a 1-sample difference between compilers is possible)
    exp_csv = os.path.join(HERE, "expected", f"pilot3_dryrun_expected_acc_{ds}.csv")
    if os.path.exists(exp_csv):
        ex = {(r["strategy"], int(r["seed"]), int(r["rep"])): (float(r["acc_pre"]), float(r["acc_post"])) for r in csv.DictReader(open(exp_csv))}
        dev, n = 0.0, 0
        for e in ev:
            if e["ph"] == "update" and e["warm"] == 0 and (e["st"], e["seed"], e["rep"]) in ex:
                a = ex[(e["st"], e["seed"], e["rep"])]
                dev = max(dev, abs(e["a0"] - a[0]), abs(e["a1"] - a[1]))
                n += 1
        print(f"accuracy vs host expectation: {n} runs, max |difference| {100 * dev:.3f} points")
    valid = (kinds["HDR"] == 1 and kinds["HDR3"] == 1 and kinds["SYNC"] == 1 and kinds["END"] == 1 and kinds["ORDER"] == 150
             and kinds["EV"] == 661 and dict(rise) == exp and kinds["WARN"] == 0 and power_ok)
    print(("VALID (structure)" if valid else "INVALID") + f" | shortest marked block {shortest:.2f} ms"
          + (" | FAKE SENSOR — not a measurement" if "fake=1" in hdr.get("HDRO", "") else ""))
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
