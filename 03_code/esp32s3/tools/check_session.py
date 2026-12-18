"""Validity check of one captured pilot session (no energy computed): python3 check_session.py <session.log>
Valid = DUT 'HDR,odcl_pilot', 'SYNC', 100 'ORDER' and 'END' present; reports block durations, V_bus, marker/EV
consistency after SYNC, logger gap/overflow counters and where marker-ring overflows happened."""
import collections
import json
import sys


def main(f):
    m = json.load(open(f + ".meta.json"))
    print("duration_s=%.0f lines=%d port=%s" % (m["end_unix"] - m["start_unix"], m["lines"], m["port"]))
    v, T, M, D = [], [], [], []
    dk = collections.Counter()
    mn = collections.defaultdict(lambda: 10**18)
    cnt = collections.Counter()
    hdr, nS, ssum, warm = None, 0, 0, 0
    for line in open(f, errors="replace"):
        p = line.rstrip("\n").split(",")
        try:
            if p[0] == "S":
                nS += 1
                ssum += int(p[2])
            elif p[0] == "V":
                v.append((int(p[2]) >> 3) * 0.004)
            elif p[0] == "M":
                M.append((int(p[1]) / 1e6, int(p[2])))
            elif p[0] == "T":
                T.append((int(p[1]) / 1e6, int(p[2]), int(p[3]), int(p[4]), int(p[5])))
            elif p[0] == "D":
                t, kind = int(p[1]) / 1e6, (p[2] if len(p) > 2 else "")
                known = ("EV", "ORDER", "IDLE_BEGIN", "SLEEP_BEGIN", "HDR", "HDR3", "SYNC", "END")
                dk[kind if kind in known else "other"] += 1
                D.append((t, kind))
                if kind == "HDR":
                    hdr = line.strip()
                if kind == "EV" and len(p) >= 14:
                    ph = p[6]
                    if ph == "update":
                        ph += "_" + p[3]
                    if ph == "adwin_n":
                        ph += "_" + str(int(float(p[13])))
                    mn[ph] = min(mn[ph], int(p[8]) - int(p[7]))
                    cnt[ph] += 1
                    warm += p[12] == "1"
        except (ValueError, IndexError):
            pass
    tt = lambda k: [round(t, 1) for t, kk in D if kk == k]
    print(hdr)
    print("D kinds:", dict(dk), "warm-up EV:", warm)
    print("HDR at", tt("HDR"), "SYNC at", tt("SYNC"), "END at", tt("END"))
    n_order = 150 if dk["HDR3"] >= 1 else 100  # 3-strategy session (HDR3 line, registration §7): 150 runs
    valid = dk["HDR"] >= 1 and dk["SYNC"] == 1 and dk["ORDER"] == n_order and dk["END"] == 1
    print("V_bus: n=%d mean=%.3f min=%.3f max=%.3f" % (len(v), sum(v) / len(v), min(v), max(v)))
    print("S: n=%d mean=%.1f LSB" % (nS, ssum / nS), "| T last (t, n, gap, fast, ovf):", T[-1])
    for ph in sorted(mn):
        print(f"  {ph:18s} n={cnt[ph]:3d} min={mn[ph]/1000:8.2f} ms")
    shortest = min(mn[ph] for ph in mn if ph not in ("idle", "sleep")) / 1000 if mn else 0
    t0 = (tt("SYNC") or [0])[0]
    last, rise = 0, collections.Counter()
    for t, mm in M:
        if t >= t0 - 1:
            ch = mm ^ last
            for b in range(4):
                if ch >> b & 1 and mm >> b & 1:
                    rise[b] += 1
        last = mm
    exp = {0: cnt["infer"] + 1, 1: cnt["detect"] + 1, 2: cnt["update_head_only"] + cnt["update_tinyol"] + cnt["update_replay"] + 1,
           3: cnt["adwin"] + sum(cnt[k] for k in cnt if k.startswith("adwin_n")) + 1}
    print("marker edges before SYNC-1s:", sum(1 for t, _ in M if t < t0 - 1), "| rising after:", dict(sorted(rise.items())),
          "| expected (EV + sync):", exp, "| match:", dict(rise) == exp)
    prev = None
    for t in T:
        if prev and t[4] != prev[4]:
            print("  marker-ring overflow jump at t=%.0f s -> ovf=%d (SYNC at %.1f s)" % (t[0], t[4], t0))
        prev = t
    print("VALID" if valid else "INVALID", "| shortest marked block %.2f ms" % shortest)


if __name__ == "__main__":
    main(sys.argv[1])
