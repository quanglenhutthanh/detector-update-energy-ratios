"""3-point INA219 calibration (registration §7): effective shunt resistance + current offset for merge_logs.py.

Set-up (DUT disconnected): bench supply 5.00 V -> INA219 VIN+ -> shunt -> VIN- -> LOAD -> GND; logger firmware
running and captured with capture_serial.py for ~10 s per point (Ctrl-C to stop):
  point 1  open circuit (no load)                 -> I_true = 0       (offset)
  point 2  R ≈ 100 Ω, ≥ 0.5 W  (≈ 50 mA)           -> I_true = V_R / R
  point 3  R ≈ 47 Ω,  ≥ 1 W    (≈ 106 mA)          -> I_true = V_R / R
Measure each R with the DMM BEFORE the run (leads shorted value subtracted), and V_R across the resistor with the
DMM DURING the run. Do NOT try to measure the 0.1 Ω shunt directly with a 2-wire DMM (lead resistance ~0.1–0.5 Ω).

Model:  I_true = g · I_nom + o,  I_nom = shunt_raw · 10 µV / 0.1 Ω   (least squares, 3 points, 1 dof -> residual)
Output: rshunt_eff = 0.1 / g, ioffset = o   ->   merge_logs.py --rshunt <rshunt_eff> --ioffset <o>
usage: python3 calibrate_shunt.py --open open.log --load load100.log <V_R volts> <R ohms> --load load47.log <V_R> <R>
       [--out calib.json]          (--selftest: synthetic check of the fit, no hardware)
"""
import argparse
import json
import sys

import numpy as np

LSB_V, R_NOM = 10e-6, 0.1


def mean_raw(path, skip_s=0.5):
    t, v = [], []
    for line in open(path, errors="replace"):
        p = line.strip().split(",")
        if p[0] == "S" and len(p) >= 3:
            try:
                t.append(int(p[1]) * 1e-6)
                v.append(int(p[2]))
            except ValueError:
                pass
    t, v = np.array(t), np.array(v, float)
    m = t > t[0] + skip_s
    return float(v[m].mean()), float(v[m].std(ddof=1) / np.sqrt(m.sum())), int(m.sum())


def fit(points):
    """points: list of (I_nom [A], I_true [A]) -> g, o, residuals [A]"""
    x, y = np.array([p[0] for p in points]), np.array([p[1] for p in points])
    A = np.vstack([x, np.ones_like(x)]).T
    (g, o), *_ = np.linalg.lstsq(A, y, rcond=None)
    return float(g), float(o), y - (g * x + o)


def report(points, labels):
    g, o, r = fit(points)
    res = dict(points=[dict(label=l, I_nom_mA=1e3 * p[0], I_true_mA=1e3 * p[1], resid_mA=1e3 * e)
                       for l, p, e in zip(labels, points, r)],
               gain=g, rshunt_eff_ohm=R_NOM / g, ioffset_A=o, resid_max_mA=float(1e3 * np.abs(r).max()))
    for q in res["points"]:
        print(f"  {q['label']:>10s}: I_nom {q['I_nom_mA']:8.3f} mA  I_true {q['I_true_mA']:8.3f} mA  residual {q['resid_mA']:+.3f} mA")
    print(f"gain {g:.5f} -> rshunt_eff = {R_NOM/g:.5f} Ω ; ioffset = {1e3*o:+.3f} mA ; max |residual| {res['resid_max_mA']:.3f} mA")
    print(f"merge_logs.py ... --rshunt {R_NOM/g:.6f} --ioffset {o:.6e}")
    return res


def selftest():
    rng = np.random.default_rng(1)
    r_true, off = 0.1023, 0.0007
    pts = []
    for I in (0.0, 5.0 / 100.2, 5.0 / 47.1):
        raw = (I - off) * r_true / LSB_V + rng.normal(0, 0.05)  # INA sees (I - off) through the real shunt
        pts.append((raw * LSB_V / R_NOM, I))
    res = report(pts, ["open", "100R", "47R"])
    ok = abs(res["rshunt_eff_ohm"] - r_true) < 1e-4 and abs(res["ioffset_A"] - off) < 2e-5
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--open")
    ap.add_argument("--load", nargs=3, action="append", metavar=("LOG", "V_R", "R"))
    ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    pts, labels = [], []
    if a.open:
        m, se, n = mean_raw(a.open)
        pts.append((m * LSB_V / R_NOM, 0.0)); labels.append("open")
    for log, v, r in a.load or []:
        m, se, n = mean_raw(log)
        pts.append((m * LSB_V / R_NOM, float(v) / float(r))); labels.append(f"{float(r):g}R")
    if len(pts) < 3:
        sys.exit("need 3 points (open + 2 loads) to fit gain + offset with a residual check")
    res = report(pts, labels)
    if a.out:
        json.dump(res, open(a.out, "w"), indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
