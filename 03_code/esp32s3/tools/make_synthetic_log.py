"""SYNTHETIC logger streams with known ground truth — tests merge_logs.py (NOT a measurement).

Follows the exact event sequence of a host dry-run (tools/host_pilot.c output: HDR/ORDER/SYNC, SLEEP, IDLE every
K runs, warm-up, INFER/DETECT/ADWIN/UPDATE per run, ADWIN_N blocks, END), and simulates what the logger would
record: INA219 mode 101 conversions every 532 µs integrating the true current, read 0–60 µs after the end of the
conversion (stamped at read time -> merge must shift by −T_conv/2), 10 µV shunt quantisation, V_bus windows
(mode 110, 250 ms) at boot and after each IDLE_BEGIN (no shunt samples there), wiring drop 0.2 Ω on V_bus,
dropped (0.5 %) and duplicated (0.2 %) samples, marker ISR jitter, a DUT clock with offset + 20 ppm drift,
baseline drift within the session (different per session) and a lower SLEEP power.
Truth per marked block: E_unit_net_mJ_true = ∫(P_true − P_idle_true(t)) dt / N.

usage: python3 make_synthetic_log.py <host_pilot_output.txt> <out_prefix> [--sessions 3] [--seed 7]
writes <out_prefix>_s<i>.log and <out_prefix>_s<i>.truth.csv
"""
import argparse

import numpy as np
import pandas as pd

RSH, VSUP, RWIRE = 0.1, 5.0, 0.2
TCONV = 532e-6
P_IDLE0, P_SLEEP = 0.250, 0.080
PHASE_BIT = {"infer": 0, "detect": 1, "update": 2, "adwin": 3, "adwin_n": 3}
BLOCK = {"infer": (0.400, 0.12), "detect": (0.380, 0.10), "adwin": (0.385, 0.10), "adwin_n": (0.390, 0.10),
         "update_head_only": (0.430, 0.11), "update_tinyol": (0.415, 0.10),
         "update_replay": (0.440, 0.20)}
DRIFT = [(+0.03, 0.000), (-0.02, 0.004), (+0.05, -0.003)]  # (relative drift over the session, offset W)


def simulate(lines, out, sess, rng):
    drift, offs = DRIFT[sess % len(DRIFT)]
    ev_idx = [i for i, l in enumerate(lines) if l.startswith("EV,")]
    seg = []      # (t0, t1, P_nominal_or_None, kind)  kind: idle | sleep | block
    D, Mk, vwin = [], [], [(0.0, 0.25)]
    t, mask, synced = 0.5, 0, False
    last_block = {}
    idle_t0 = sleep_t0 = None
    truth_blocks = []
    for i, l in enumerate(lines):
        f = l.split(",")
        if f[0] == "MK":
            mid, lev = int(f[1]), int(f[2])
            mask = mask | (1 << mid) if lev else mask & ~(1 << mid)
            te = t + abs(rng.normal(0, 2e-6))
            te = max(te, Mk[-1][0] + 1e-6) if Mk else te  # ISR order = pin order
            Mk.append((te, mask))
            if lev and synced:  # a measured block starts: find its event to know phase / power
                j = next(k for k in ev_idx if k > i and PHASE_BIT.get(lines[k].split(",")[4]) == mid)
                e = lines[j].split(",")
                key = "update_" + e[1] if e[4] == "update" else e[4]
                P, d = BLOCK[key]
                d *= 1 + 0.03 * rng.standard_normal()
                P *= 1 + 0.02 * rng.standard_normal()
                seg.append((t, t + d, P, "block"))
                last_block[mid] = (t, t + d, j, P)
                t += d
        elif f[0] == "DL":
            seg.append((t, t + int(f[1]) / 1e3, None, "idle")); t += int(f[1]) / 1e3
        elif f[0] == "SL":
            seg.append((t, t + int(f[1]) / 1e3, None, "sleep")); t += int(f[1]) / 1e3
        else:
            if l == "IDLE_BEGIN":
                idle_t0 = t
                vwin.append((t + 0.001, t + 0.251))
            elif l == "SLEEP_BEGIN":
                sleep_t0 = t
            elif f[0] == "SYNC":
                synced = True
            if f[0] == "EV":
                ph = f[4]
                if ph == "idle":
                    a, b = idle_t0, t
                elif ph == "sleep":
                    a, b = sleep_t0, t
                else:
                    a, b, j, P = last_block[PHASE_BIT[ph]]
                    truth_blocks.append((i, a, b, P, f))
                l = ",".join(f[:5] + [str(dut_us(a)), str(dut_us(b))] + f[7:])
            t += 0.0005
            D.append((t, l))
    T_end = t + 0.5
    T0 = 0.5

    def base(x):  # true idle power at time x (drifting baseline)
        return P_IDLE0 + offs + P_IDLE0 * drift * (np.asarray(x) - T0) / (T_end - T0)

    # piecewise current on a fine grid: segment edges -> cumulative charge for exact conversion averages
    edges = np.array(sorted({0.0, T_end, *[s[0] for s in seg], *[s[1] for s in seg]}))
    mids = (edges[:-1] + edges[1:]) / 2
    Pn = base(mids).copy()
    for a, b, P, kind in seg:
        m = (mids > a) & (mids < b)
        if kind == "sleep":
            Pn[m] = P_SLEEP
        elif kind == "block":
            Pn[m] = P + (base(mids[m]) - P_IDLE0)  # block power moves with the baseline drift
    # baseline drift inside long idle/sleep-free stretches is linear; refine idle pieces into 50 ms steps
    fine = np.unique(np.concatenate([edges, np.arange(0, T_end, 0.05)]))
    fm = (fine[:-1] + fine[1:]) / 2
    k = np.searchsorted(edges, fm, side="right") - 1
    Pf = Pn[np.clip(k, 0, len(Pn) - 1)]
    is_idle = np.isclose(Pf, base(mids)[np.clip(k, 0, len(Pn) - 1)])
    Pf = np.where(is_idle, base(fm), Pf)
    If = Pf / VSUP
    Q = np.concatenate([[0], np.cumsum(If * np.diff(fine))])
    # conversions
    c = np.arange(TCONV, T_end, TCONV)
    in_v = np.zeros(len(c), bool)
    for a, b in vwin:
        in_v |= (c > a) & (c - TCONV < b)
    cs = c[~in_v]
    Iavg = (np.interp(cs, fine, Q) - np.interp(cs - TCONV, fine, Q)) / TCONV
    Iavg += 0.0015 * rng.standard_normal(len(cs))
    sh = np.round(Iavg * RSH / 10e-6).astype(int)
    tread = cs + rng.uniform(0, 60e-6, len(cs))
    keep = rng.random(len(cs)) > 0.005
    S = [(x, f"S,{int(round(x*1e6))},{v}") for x, v in zip(tread[keep], sh[keep])]
    dup = np.where(rng.random(len(cs)) < 0.002)[0]
    S += [(tread[i] + 40e-6, f"S,{int(round((tread[i]+40e-6)*1e6))},{sh[i]}") for i in dup]
    Vl = []
    for a, b in vwin:
        for x in np.arange(a + TCONV, b, TCONV):
            k2 = min(np.searchsorted(fine, x) - 1, len(If) - 1)
            vb = VSUP - RWIRE * If[max(k2, 0)]
            Vl.append((x, f"V,{int(round(x*1e6))},{(int(round(vb/4e-3)) << 3) | 2}"))
        Vl += [(a - 1e-4, f"B,{int(round((a-1e-4)*1e6))},6"), (b, f"B,{int(round(b*1e6))},5")]
    lines_out = [(0.0, "HDR,odcl_logger,SYNTHETIC,tconv_us=532,sampling=cnvr,markers=4/5/6/7")]
    lines_out += S + Vl + [(x, f"M,{int(round(x*1e6))},{m}") for x, m in Mk]
    lines_out += [(x, f"D,{int(round(x*1e6))},{l}") for x, l in D]
    lines_out.sort(key=lambda z: z[0])
    with open(out + ".log", "w") as fh:
        fh.write("\n".join(l for _, l in lines_out) + "\n")
    # truth: true power = V_true * I with the wiring drop
    truth = []
    for _, a, b, P, f in truth_blocks:
        g = np.linspace(a, b, 200)
        Pb = P + (base(g) - P_IDLE0)
        Pt = (VSUP - RWIRE * Pb / VSUP) * Pb / VSUP
        Pi = (VSUP - RWIRE * base(g) / VSUP) * base(g) / VSUP
        E = np.trapezoid(Pt - Pi, g)
        truth.append(dict(session=sess, strategy=f[1], seed=int(f[2]), rep=int(f[3]), phase=f[4], N=int(f[7]),
                          warmup=int(f[10]), extra=float(f[11]), E_unit_net_mJ_true=1e3 * E / int(f[7])))
    pd.DataFrame(truth).to_csv(out + ".truth.csv", index=False)
    return len(lines_out), len(truth)


def dut_us(x):
    return int(round(((x - 0.3) * (1 + 20e-6) + 100.0) * 1e6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dryrun")
    ap.add_argument("out")
    ap.add_argument("--sessions", type=int, default=3)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    lines = [l.rstrip("\n") for l in open(a.dryrun) if l.strip()]
    for s in range(a.sessions):
        rng = np.random.default_rng(a.seed + s)
        n, m = simulate(lines, f"{a.out}_s{s}", s, rng)
        print(f"SYNTHETIC session {s}: {n} lines, {m} blocks -> {a.out}_s{s}.log")


if __name__ == "__main__":
    main()
