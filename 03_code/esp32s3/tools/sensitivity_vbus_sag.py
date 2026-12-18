"""Sensitivity analysis declared in registration §7: V_bus is only measured in IDLE and interpolated,
but the supply sags with load. Correct V_bus with the load current,
    V(I) = V_idle_interp(t) - R_src * (I(t) - I_idle_ref(t)),
with R_src fitted on the three calibration points (V_bus at VIN- vs calibrated current), and recompute the block
energies. Reported NEXT TO the primary result, never instead of it. merge_logs.py is not modified.

usage: python3 sensitivity_vbus_sag.py --cal <calibration dir> --out <file.json> --rshunt R --ioffset A <s1.log> ...
"""
import argparse
import bisect
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merge_logs as ml  # noqa: E402


def r_source(cal_dir, rshunt, ioff):
    pts = []
    for name in ("cal2_open.log", "cal2_r220.log", "cal2_r110.log"):
        S, V, M, D, T, Bm, h = ml.parse(os.path.join(cal_dir, name))
        S, V = np.array(S, float), np.array(V, float)
        m = S[:, 0] > S[0, 0] + 0.5
        i = S[m, 1].mean() * ml.SHUNT_LSB_V / rshunt + ioff
        v = ((V[1:, 1].astype(np.int64) >> 3) * ml.BUS_LSB_V).mean()  # first sample of the window dropped
        pts.append((float(i), float(v)))
    i, v = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    slope, icpt = np.polyfit(i, v, 1)
    return float(-slope), float(icpt), pts, float(np.abs(v - (slope * i + icpt)).max())


def session(path, rshunt, ioff, R, sid):
    X, info = ml.merge_session(path, rshunt, ioff, sid)
    S, V, M, D, T, Bm, h = ml.parse(path)
    tV, drop = [v[0] for v in V], set()
    for tb, mode in Bm:  # same three ingestion rules as merge_logs.merge_session
        if mode == 6:
            k = bisect.bisect_left(tV, tb)
            if k < len(V) and tV[k] - tb < 0.3:
                drop.add(k)
    V = [v for k, v in enumerate(V) if k not in drop]
    t_hdr = max(t for t, l in D if l.startswith("HDR,odcl_pilot"))
    V = [v for v in V if v[0] >= t_hdr]
    tconv = float(ml.hdr_field(h, "tconv_us", "532")) * 1e-6
    S = np.array(S, float)
    ts = S[:, 0] - tconv / 2
    I = S[:, 1] * ml.SHUNT_LSB_V / rshunt + ioff
    V = np.array(V, float)
    tv, vv = V[:, 0] - tconv / 2, (V[:, 1].astype(np.int64) >> 3) * ml.BUS_LSB_V
    Vb = np.interp(ts, tv, vv)
    cut = np.where(np.diff(tv) > 1.0)[0]  # V_bus windows = clusters of V samples
    ends = np.r_[cut, len(tv) - 1]
    tw, iw = [], []
    for b in ends:  # idle current right after each window (still inside the 2 s IDLE block)
        m = (ts > tv[b] + 0.05) & (ts < tv[b] + 1.0)
        if m.sum() > 50:
            tw.append(tv[b] + 0.5)
            iw.append(float(np.median(I[m])))
    Iref = np.interp(ts, tw, iw)
    Vc = Vb - R * (I - Iref)
    P, Pc = Vb * I, Vc * I
    chk, cor, vact = [], [], []
    for a, b in zip(X.t_rise.values, X.t_fall.values):
        chk.append(ml.energy(ts, P, a, b)[0])
        cor.append(ml.energy(ts, Pc, a, b)[0])
        lo, hi = np.searchsorted(ts, [a, b])
        vact.append((float(Vb[lo:hi].mean()), float(Vc[lo:hi].mean()), float(I[lo:hi].mean())))
    X = X.copy()
    X["E_gross_chk"], X["E_gross_corr"] = chk, cor
    X["E_net_corr"] = X.E_gross_corr - X.P_idle_W * X.dur_s
    X["V_idle_interp"], X["V_corr"], X["I_mean_A"] = [v[0] for v in vact], [v[1] for v in vact], [v[2] for v in vact]
    diag = dict(session=sid, replicate_max_rel_err=float((np.abs(X.E_gross_chk - X.E_gross_J) / X.E_gross_J).max()),
                I_idle_mA=[round(1e3 * x, 2) for x in iw[:3]], n_windows=len(iw))
    return X, diag


def unit(X, col, phase, strategy=None):
    m = (X.warmup == 0) & (X.phase == phase)
    if strategy:
        m &= X.strategy == strategy
    return float((1e3 * X.loc[m, col] / X.loc[m, "N"]).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--cal", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rshunt", type=float, required=True)
    ap.add_argument("--ioffset", type=float, required=True)
    a = ap.parse_args()
    R, v0, pts, res = r_source(a.cal, a.rshunt, a.ioffset)
    import pandas as pd
    parts, diags = [], []
    for k, p in enumerate(a.logs):
        X, d = session(p, a.rshunt, a.ioffset, R, k)
        parts.append(X)
        diags.append(d)
    X = pd.concat(parts, ignore_index=True)
    out = dict(R_src_ohm=R, V0=v0, cal_points_A_V=pts, cal_fit_resid_max_V=res, sessions=diags, rows=int(len(X)), q={})
    q = out["q"]
    three = "replay" in set(X.strategy)  # 3-strategy sessions (registration §7); 2-strategy output unchanged
    for name, ph, st in (("E_u_head_only", "update", "head_only"), ("E_u_tinyol", "update", "tinyol"),
                         ("E_i", "infer", None), ("E_d_ph", "detect", None), ("E_d_adwin", "adwin", None))\
            + ((("E_u_replay", "update", "replay"),) if three else ()):
        p0, p1 = unit(X, "E_net_J", ph, st), unit(X, "E_net_corr", ph, st)
        g0, g1 = unit(X, "E_gross_J", ph, st), unit(X, "E_gross_corr", ph, st)
        q[name] = dict(net_primary_mJ=p0, net_corrected_mJ=p1, net_change_pct=100 * (p1 / p0 - 1),
                       gross_primary_mJ=g0, gross_corrected_mJ=g1, gross_change_pct=100 * (g1 / g0 - 1))
    for tag, col in (("primary", "net_primary_mJ"), ("corrected", "net_corrected_mJ")):
        eh, et = q["E_u_head_only"][col], q["E_u_tinyol"][col]
        out["ratio_tinyol_over_head_" + tag] = et / eh
        out["kappa_nd0_" + tag] = {"ph/head_only": q["E_d_ph"][col] / eh, "ph/tinyol": q["E_d_ph"][col] / et,
                                   "adwin/head_only": q["E_d_adwin"][col] / eh, "adwin/tinyol": q["E_d_adwin"][col] / et}
        if three:
            er = q["E_u_replay"][col]
            out["ratio_replay_over_head_" + tag] = er / eh
            out["kappa_nd0_" + tag].update({"ph/replay": q["E_d_ph"][col] / er, "adwin/replay": q["E_d_adwin"][col] / er})
    m = (X.warmup == 0)
    out["block_means"] = {ph: dict(V_idle_interp=float(X[m & (X.phase == ph)].V_idle_interp.mean()),
                                   V_corrected=float(X[m & (X.phase == ph)].V_corr.mean()),
                                   I_mA=float(1e3 * X[m & (X.phase == ph)].I_mean_A.mean()))
                          for ph in ("infer", "detect", "adwin", "update")}
    json.dump(out, open(a.out, "w"), indent=2)
    print(json.dumps({k: out[k] for k in out if k not in ("cal_points_A_V",)}, indent=1)[:6000])


if __name__ == "__main__":
    main()
