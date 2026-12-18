"""ESP32-S3 pilot — merge logger streams (INA219 samples + GPIO marker edges + DUT event lines) of one or more
sessions into per-block energies, then compute the pilot outputs and the registered stop rules (registration §5, §7).

usage: python3 merge_logs.py --out <dir> <session1.log> [<session2.log> ...] [--rshunt R] [--ioffset A]
outputs: <dir>/phases.csv, <dir>/summary.json, <dir>/summary.md

Energy (per marked window, logger clock):
  sample time   = read time − T_conv/2 (integrating ADC; logger stamps the read)
  P(t)          = V_bus(t) · I(t);  I = shunt_raw · 10 µV / rshunt + ioffset  (rshunt/ioffset from calibrate_shunt.py)
                  V_bus(t) interpolated between the bus-voltage windows (boot + every IDLE; mode 110)
  E_gross       = ∫ P dt over the window (trapezoid, linear interpolation at the edges)
  E_net,idle    = E_gross − ∫ P_idle(t) dt, P_idle(t) interpolated in time between IDLE blocks   (PRIMARY, registration)
  E_net,sleep   = E_gross − P_sleep · duration (secondary)
  unit energy   = E / N  (N = samples for infer/detect/adwin, updates for update, checks for adwin_n)
Outputs: E_u per strategy (CV, CI, between-session spread, ANOVA by seed), E_i, E_d(PH), E_d(ADWIN) per sample,
  ADWIN check cost fit E(n) = a + b·n, κ = E_d/E_u (n_d = 0) and (E_d + E_i)/E_u (n_d = 1) vs κ* (Theorem 3),
  η original (device Δacc) and η combined (device E_u / host Δacc, independent bootstrap; registration §7),
  device-vs-host accuracy check (registration §7), sensitivity without seed 1 / failed seeds.
Stop rules: 1 = CV(E_u) > 20 % (both datasets); 2 = CWRU only: CI of combined η overlap or η undefined
  (Gas: η reported only — decision A, registration §7).
"""
import argparse
import bisect
import json
import os
import sys

import numpy as np
import pandas as pd
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "..", "host_analysis", "results")
SHUNT_LSB_V = 10e-6      # INA219 shunt-voltage LSB
BUS_LSB_V = 4e-3         # INA219 bus-voltage LSB (reg >> 3)
PHASE_BIT = {"infer": 0, "detect": 1, "update": 2, "adwin": 3, "adwin_n": 3}
UNMARKED = ("idle", "idle_end", "sleep")
B_BOOT = 10000
ACC_TOL_PTS = 0.1


# ----------------------------------------------------------------------------- parsing
class Unwrap:
    """32-bit µs counter -> seconds, tolerant to small backward jumps between line types"""

    def __init__(self):
        self.last, self.wraps = None, 0

    def __call__(self, t):
        if self.last is not None and t < self.last - (1 << 31):
            self.wraps += 1
        elif self.last is not None and t > self.last + (1 << 31) and self.wraps:
            return (t + (self.wraps - 1) * (1 << 32)) * 1e-6  # late line from before the wrap
        self.last = t
        return (t + self.wraps * (1 << 32)) * 1e-6


def parse(path):
    S, V, M, D, T, Bm, hdr = [], [], [], [], [], [], []
    uw = Unwrap()
    with open(path, errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            p = line.split(",")
            try:
                if p[0] == "S":
                    t = uw(int(p[1]))
                    S.append((t, int(p[2]), int(p[3]) if len(p) > 3 else -1))
                elif p[0] == "V":
                    V.append((uw(int(p[1])), int(p[2])))
                elif p[0] == "M":
                    M.append((uw(int(p[1])), int(p[2])))
                elif p[0] == "D":
                    D.append((uw(int(p[1])), line.split(",", 2)[2]))
                elif p[0] == "T":
                    T.append((uw(int(p[1])), *map(int, p[2:6])))
                elif p[0] == "B":
                    Bm.append((uw(int(p[1])), int(p[2])))
                elif p[0] == "HDR":
                    hdr.append(line.strip())
            except (ValueError, IndexError):
                continue  # truncated line
    return S, V, M, D, T, Bm, hdr


def hdr_field(hdr, key, default=None):
    for h in hdr:
        for kv in h.split(","):
            if kv.startswith(key + "="):
                return kv.split("=", 1)[1]
    return default


def intervals(M):
    """per bit: list of (t_rise, t_fall); the initial sync pulse (>= 3 bits high) is removed"""
    out = {b: [] for b in range(4)}
    prev, rise, sync = 0, {}, None
    for ti, m in M:
        if sync is None and bin(m).count("1") >= 3:
            sync = ti
        for b in range(4):
            was, now = (prev >> b) & 1, (m >> b) & 1
            if now and not was:
                rise[b] = ti
            elif was and not now and b in rise:
                out[b].append((rise.pop(b), ti))
        prev = m
    if sync is not None:
        for b in range(4):
            out[b] = [iv for iv in out[b] if iv[0] > sync + 1e-4]
    return out


def energy(ts, P, a, b):
    """trapezoidal integral of P over [a, b] with linear interpolation at the edges; returns (E, n_samples)"""
    i = (ts > a) & (ts < b)
    tt = np.concatenate([[a], ts[i], [b]])
    pp = np.concatenate([[np.interp(a, ts, P)], P[i], [np.interp(b, ts, P)]])
    return float(np.trapezoid(pp, tt)), int(i.sum())


# ----------------------------------------------------------------------------- one session
def merge_session(path, rshunt, ioffset, sid):
    S, V, M, D, T, Bm, hdr_l = parse(path)
    # Found on hardware dry runs, before any official session: powering up or resetting the DUT
    # floods the marker lines with noise (~4000 edges, some with >= 3 bits high) BEFORE the session starts, and
    # intervals() took such an edge for the sync pulse. The DUT prints "HDR,odcl_pilot,..." right before the sync
    # pulse, so keep only the marker edges and DUT lines from the last such header on (this also drops the tail
    # of a previous run if the capture started while the DUT was still running).
    # Found AFTER the first Gas summary (session 3 had P_sleep = 13 mW instead of ~25 mW): the first
    # V_bus sample after a switch to bus mode ("B,<t>,6") can still be the register value of the PREVIOUS bus
    # window (seen: 0.012 V left over from the boot window taken with the supply unplugged). Drop the first
    # V_bus sample of every window, for all windows and sessions alike (459 of 460 samples remain).
    n_stale_V = 0
    if V and Bm:
        tV = [v[0] for v in V]
        drop = set()
        for tb, mode in Bm:
            if mode == 6:
                i = bisect.bisect_left(tV, tb)
                if i < len(V) and tV[i] - tb < 0.3:
                    drop.add(i)
        n_stale_V = len(drop)
        V = [v for i, v in enumerate(V) if i not in drop]
    t_dut_hdr = max((t for t, l in D if l.startswith("HDR,odcl_pilot")), default=None)
    n_pre_M = n_pre_V = 0
    if t_dut_hdr is not None:
        n_pre_M = sum(1 for m in M if m[0] < t_dut_hdr)
        M = [m for m in M if m[0] >= t_dut_hdr]
        D = [d for d in D if d[0] >= t_dut_hdr]
        # Same principle for V_bus: the logger's boot window can fall before the DUT supply is switched on
        # (cold-start procedure: supply plugged in after the capture starts) and then reads ~0 V; np.interp
        # would ramp V_bus from 0 V up to the first in-session window (first IDLE), corrupting the SLEEP block
        # at the start. Keep only the V_bus windows of the session; np.interp then holds the first one flat.
        V_in = [v for v in V if v[0] >= t_dut_hdr]
        if V_in:
            n_pre_V = len(V) - len(V_in)
            V = V_in
    dut_hdr = [d[1] for d in D if d[1].startswith("HDR,") or d[1].startswith("DIAG,")]
    hdr = hdr_l + dut_hdr
    synthetic = any("SYNTHETIC" in h for h in hdr)
    dataset = hdr_field(dut_hdr, "dataset", "gas")
    tconv = float(hdr_field(hdr_l, "tconv_us", "532")) * 1e-6
    S = np.array(S, dtype=float)
    ts = S[:, 0] - tconv / 2
    I = S[:, 1] * SHUNT_LSB_V / rshunt + ioffset
    if len(V):
        V = np.array(V, dtype=float)
        tv, vv = V[:, 0] - tconv / 2, (V[:, 1].astype(np.int64) >> 3) * BUS_LSB_V
    else:  # older log format: bus value in every S line
        tv, vv = ts, (S[:, 2].astype(np.int64) >> 3) * BUS_LSB_V
    Vb = np.interp(ts, tv, vv)
    P = Vb * I
    iv = intervals(M)
    uw = Unwrap()
    ev = []
    for t, line in D:
        f = line.split(",")
        if f[0] != "EV":
            continue
        ev.append(dict(t_log=t, strategy=f[1], seed=int(f[2]), rep=int(f[3]), phase=f[4],
                       t0_dut=uw(int(f[5])), t1_dut=uw(int(f[6])), N=int(f[7]), acc_pre=float(f[8]),
                       acc_post=float(f[9]), warmup=int(f[10]) if len(f) > 10 else 0,
                       extra=float(f[11]) if len(f) > 11 else -1.0))
    ev = pd.DataFrame(ev)
    rows = []
    for bit in range(4):
        e = ev[ev.phase.map(PHASE_BIT) == bit].sort_values("t_log").reset_index(drop=True)
        w = iv[bit]
        if len(e) != len(w):
            raise RuntimeError(f"{path}: bit {bit}: {len(e)} DUT events vs {len(w)} marker windows — log incomplete?")
        for k, r in e.iterrows():
            a, b = w[k]
            Eg, n = energy(ts, P, a, b)
            m = (ts > a) & (ts < b)
            rows.append(dict(r, session=sid, t_rise=a, t_fall=b, dur_s=b - a, dur_dut_s=r.t1_dut - r.t0_dut,
                             E_gross_J=Eg, n_samples=n, P_mean_W=float(P[m].mean()) if n else np.nan,
                             V_mean=float(Vb[m].mean()) if n else np.nan))
    X = pd.DataFrame(rows)
    # DUT clock -> logger clock (for the unmarked IDLE / SLEEP windows): fit t_fall ~ t1_dut
    A = np.vstack([X.t1_dut, np.ones(len(X))]).T
    slope, off = np.linalg.lstsq(A, X.t_fall, rcond=None)[0]
    resid = X.t_fall - (slope * X.t1_dut + off)
    base = []
    for _, r in ev[ev.phase.isin(UNMARKED)].iterrows():
        a, b = slope * r.t0_dut + off, slope * r.t1_dut + off
        lo = a + (0.4 if r.phase != "sleep" else 0.1)  # skip the V_bus window at the start of IDLE
        m = (ts > lo) & (ts < b - 0.1)
        base.append(dict(kind="sleep" if r.phase == "sleep" else "idle", t_mid=(lo + b - 0.1) / 2,
                         P_W=float(np.median(P[m])) if m.sum() else np.nan, n=int(m.sum())))
    base = pd.DataFrame(base)
    bi = base[(base.kind == "idle") & base.P_W.notna()].sort_values("t_mid")
    bs = base[(base.kind == "sleep") & base.P_W.notna()]
    P_sleep = float(bs.P_W.mean()) if len(bs) else np.nan
    mid = (X.t_rise + X.t_fall) / 2
    X["P_idle_W"] = np.interp(mid, bi.t_mid, bi.P_W)
    X["E_net_J"] = X.E_gross_J - X.P_idle_W * X.dur_s
    X["E_net_sleep_J"] = X.E_gross_J - P_sleep * X.dur_s
    for col, src in (("E_unit_net_mJ", "E_net_J"), ("E_unit_gross_mJ", "E_gross_J"), ("E_unit_net_sleep_mJ", "E_net_sleep_J")):
        X[col] = 1e3 * X[src] / X.N
    lsb_P = X.V_mean * SHUNT_LSB_V / rshunt
    X["low_snr"] = (X.P_mean_W - X.P_idle_W) < 10 * lsb_P
    X["u_quant_mJ_unit"] = 1e3 * lsb_P / np.sqrt(12) * X.dur_s / np.sqrt(X.n_samples.clip(lower=1)) / X.N
    X["dataset"] = dataset
    dt = np.diff(S[:, 0])
    info = dict(log=os.path.basename(path), session=sid, dataset=dataset, synthetic=synthetic,
                tconv_us=tconv * 1e6, n_samples=int(len(S)),
                gap_gt_1p5tconv=int((dt > 1.5 * tconv).sum()), fast_lt_0p5tconv=int((dt < 0.5 * tconv).sum()),
                logger_T_last=list(T[-1][1:]) if T else None,
                V_bus_mean=float(np.mean(vv)), V_bus_range=[float(np.min(vv)), float(np.max(vv))],
                P_idle_W=bi.P_W.tolist(), P_idle_drift_rel=float((bi.P_W.max() - bi.P_W.min()) / bi.P_W.mean()) if len(bi) else np.nan,
                P_sleep_W=P_sleep,
                clock=dict(slope=float(slope), offset_s=float(off), resid_max_us=float(1e6 * np.abs(resid).max()),
                           dur_mismatch_max_us=float(1e6 * np.abs(X.dur_s - X.dur_dut_s).max())),
                n_low_snr=int(X.low_snr.sum()),
                marker_edges_before_dut_hdr=int(n_pre_M), vbus_samples_before_dut_hdr=int(n_pre_V),
                vbus_first_samples_dropped=int(n_stale_V), t_dut_hdr_s=None if t_dut_hdr is None else float(t_dut_hdr))
    return X, info


# ----------------------------------------------------------------------------- statistics
def groups_by_seed(df, cols):
    return [tuple(g[c].to_numpy(float) for c in cols) for _, g in df.groupby("seed")]


def boot2(groups, stat, B=B_BOOT, rng=None):
    """two-level bootstrap (seed -> rows). groups: list (per seed) of tuples of equally long arrays.
    stat(tuple of concatenated arrays) -> float. Returns the B bootstrap values."""
    rng = rng or np.random.default_rng(0)
    k = len(groups)
    out = np.empty(B)
    for b in range(B):
        parts = []
        for s in rng.integers(0, k, k):
            g = groups[s]
            i = rng.integers(0, len(g[0]), len(g[0]))
            parts.append(tuple(a[i] for a in g))
        out[b] = stat(tuple(np.concatenate([p[c] for p in parts]) for c in range(len(groups[0]))))
    return out


def ci(x):
    return [float(v) for v in np.percentile(x, [2.5, 97.5])]


def overlap(a, b):
    return not (a[1] < b[0] or b[1] < a[0])


def eta_block(U, Dh, rng, seeds_keep=None):
    """η original (device rows, paired) and combined (device E_u / host Δacc, independent) per strategy"""
    out = {}
    for st, g in U.groupby("strategy"):
        if seeds_keep is not None:
            g = g[g.seed.isin(seeds_keep)]
        ge = groups_by_seed(g, ["E_unit_net_mJ", "dacc_pts"])
        bE = boot2([(x[0],) for x in ge], lambda t: t[0].mean(), rng=rng)
        bD = boot2([(x[1],) for x in ge], lambda t: t[0].mean(), rng=rng)
        bR = boot2(ge, lambda t: t[0].mean() / t[1].mean(), rng=rng)
        d_ci = ci(bD)
        o = dict(E_u_net_mJ=float(g.E_unit_net_mJ.mean()), dacc_device_pts=float(g.dacc_pts.mean()),
                 dacc_device_ci=d_ci, eta_original_defined=bool(d_ci[0] > 0))
        o["eta_original"] = float(g.E_unit_net_mJ.mean() / g.dacc_pts.mean()) if o["eta_original_defined"] else None
        o["eta_original_ci"] = ci(bR) if o["eta_original_defined"] else None
        if Dh is not None:
            h = Dh[Dh.strategy == st]
            if seeds_keep is not None:
                h = h[h.seed.isin(seeds_keep)]
            gh = [(x.dacc.to_numpy(float),) for _, x in h.groupby("seed")]
            bH = boot2(gh, lambda t: t[0].mean(), rng=rng)
            h_ci = ci(bH)
            o.update(dacc_host_pts=float(h.dacc.mean()), dacc_host_ci=h_ci, dacc_host_n_seeds=len(gh),
                     eta_combined_defined=bool(h_ci[0] > 0))
            o["eta_combined"] = float(g.E_unit_net_mJ.mean() / h.dacc.mean()) if o["eta_combined_defined"] else None
            o["eta_combined_ci"] = ci(bE / bH) if o["eta_combined_defined"] else None
        out[st] = o
    return out


def host_dacc(dataset, path=None):
    path = path or os.path.join(RES, "dacc_extended.csv" if dataset == "gas" else "dacc_extended_cwru.csv")
    if not os.path.exists(path):
        return None, []
    e = pd.read_csv(path)
    rows = []
    for st in ("head_only", "tinyol"):
        rows.append(pd.DataFrame(dict(strategy=st, seed=e.seed, window=e.window,
                                      dacc=100 * (e[f"acc_post_{st}"] - e.acc_pre))))
    failed = sorted(int(s) for s in e.groupby("seed").src_train_acc.first().pipe(lambda x: x[x < 0.8]).index)
    return pd.concat(rows), failed


def analyse(X, infos, args):
    dataset = X.dataset.iloc[0]
    rng = np.random.default_rng(0x013528FF)
    Xm = X[X.warmup == 0]
    U = Xm[Xm.phase == "update"].copy()
    U["dacc_pts"] = 100 * (U.acc_post - U.acc_pre)
    res = dict(dataset=dataset, synthetic=any(i["synthetic"] for i in infos), sessions=infos,
               n_sessions=len(infos), excluded_warmup_rows=int((X.warmup == 1).sum()), strategies={})
    # --- device accuracy vs host dry-run
    three = "replay" in set(U.strategy)  # 3-strategy session (registration §7)
    exp_path = args.expected or os.path.join(RES, f"pilot{'3' if three else ''}_dryrun_expected_acc_{dataset}.csv")
    if os.path.exists(exp_path):
        ex = pd.read_csv(exp_path)
        m = U.merge(ex, on=["strategy", "seed", "rep"], suffixes=("", "_host"))
        dev = max((m.acc_pre - m.acc_pre_host).abs().max(), (m.acc_post - m.acc_post_host).abs().max()) * 100
        res["acc_check"] = dict(expected=os.path.relpath(exp_path, HERE), n=len(m), max_abs_diff_pts=float(dev),
                                flag=bool(dev > ACC_TOL_PTS))
    # --- E_u per strategy
    for st, g in U.groupby("strategy"):
        E = g.E_unit_net_mJ
        bE = boot2(groups_by_seed(g, ["E_unit_net_mJ"]), lambda t: t[0].mean(), rng=rng)
        sess = g.groupby("session").E_unit_net_mJ.mean()
        seeds = [x.E_unit_net_mJ.to_numpy() for _, x in g.groupby("seed")]
        F, p = stats.f_oneway(*seeds) if len(seeds) > 1 else (np.nan, np.nan)
        seed_dev = float(np.max(np.abs([s.mean() for s in seeds] - E.mean())) / E.mean())
        res["strategies"][st] = dict(
            n=len(g), E_u_net_mJ_mean=float(E.mean()), E_u_net_mJ_sd=float(E.std(ddof=1)),
            E_u_cv=float(E.std(ddof=1) / E.mean()), E_u_ci=ci(bE),
            E_u_gross_mJ_mean=float(g.E_unit_gross_mJ.mean()), E_u_net_sleep_mJ_mean=float(g.E_unit_net_sleep_mJ.mean()),
            E_u_session_means=[float(v) for v in sess], E_u_between_session_cv=float(sess.std(ddof=1) / sess.mean()) if len(sess) > 1 else None,
            anova_seed_F=float(F), anova_seed_p=float(p), seed_mean_max_rel_dev=seed_dev,
            seed_effect_flag=bool(p < 0.01 and seed_dev > 0.05),
            u_quant_mJ_median=float(g.u_quant_mJ_unit.median()), n_low_snr=int(g.low_snr.sum()),
            stop1_cv_gt_20pct=bool(E.std(ddof=1) / E.mean() > 0.20))
    # --- E_i, E_d per sample
    for ph in ("infer", "detect", "adwin"):
        g = Xm[Xm.phase == ph]
        b = boot2(groups_by_seed(g, ["E_unit_net_mJ"]), lambda t: t[0].mean(), rng=rng)
        res[f"E_{ph}_unit_net_mJ"] = dict(mean=float(g.E_unit_net_mJ.mean()), sd=float(g.E_unit_net_mJ.std(ddof=1)), ci=ci(b),
                                          gross_mean=float(g.E_unit_gross_mJ.mean()))
    res["adwin_mean_window_len"] = float(Xm[Xm.phase == "adwin"].extra.mean())
    an = Xm[Xm.phase == "adwin_n"]
    if len(an):
        bb, aa = np.polyfit(an.extra, an.E_unit_net_mJ, 1)
        res["adwin_check_fit"] = dict(a_mJ=float(aa), b_mJ_per_sample=float(bb),
                                      per_n={str(int(n)): float(x.E_unit_net_mJ.mean()) for n, x in an.groupby("extra")},
                                      note="E_check(n) = a + b·n; per-sample detector energy at window length L ≈ E_check(L)/32")
    # --- η
    Dh, failed = host_dacc(dataset, args.dacc_host)
    if three and Dh is not None and not args.dacc_host:
        rp = os.path.join(RES, "dacc_extended_replay.csv" if dataset == "gas" else "dacc_extended_replay_cwru.csv")
        if os.path.exists(rp):
            e3 = pd.read_csv(rp)
            Dh = pd.concat([Dh, pd.DataFrame(dict(strategy="replay", seed=e3.seed, window=e3.window,
                                                  dacc=100 * (e3.acc_post_replay - e3.acc_pre)))])
    res["host_failed_seeds"] = failed
    res["eta"] = eta_block(U, Dh, rng)
    sens = {}
    for tag, drop in (("without_seed1", [1]), ("without_failed", failed)):
        if drop:
            keep_dev = [s for s in U.seed.unique() if s not in drop]
            keep_all = keep_dev + ([s for s in Dh.seed.unique() if s not in drop and s not in keep_dev] if Dh is not None else [])
            sens[tag] = eta_block(U, Dh, rng, seeds_keep=keep_all)
    res["eta_sensitivity"] = sens
    # paired (by seed) ratio / difference of η original — secondary, registration §7
    if all(v["eta_original_defined"] for v in res["eta"].values()) and len(res["eta"]) == 2:
        H, Tn = (U[U.strategy == s] for s in ("head_only", "tinyol"))
        seeds = sorted(set(H.seed) & set(Tn.seed))
        r_b, d_b = np.empty(B_BOOT), np.empty(B_BOOT)
        gh = {s: H[H.seed == s][["E_unit_net_mJ", "dacc_pts"]].to_numpy() for s in seeds}
        gt = {s: Tn[Tn.seed == s][["E_unit_net_mJ", "dacc_pts"]].to_numpy() for s in seeds}
        for b in range(B_BOOT):
            ss = rng.choice(seeds, len(seeds))
            h = np.vstack([gh[s][rng.integers(0, len(gh[s]), len(gh[s]))] for s in ss])
            t = np.vstack([gt[s][rng.integers(0, len(gt[s]), len(gt[s]))] for s in ss])
            eh, et = h[:, 0].mean() / h[:, 1].mean(), t[:, 0].mean() / t[:, 1].mean()
            r_b[b], d_b[b] = et / eh, eh - et
        res["eta_original_paired"] = dict(ratio_tinyol_over_head_ci=ci(r_b), diff_head_minus_tinyol_ci=ci(d_b))
    # --- κ vs κ*
    mcp_path = args.model_params or os.path.join(RES, "model_check_params_from_replay.csv")
    mcp = pd.read_csv(mcp_path) if os.path.exists(mcp_path) else None
    Ei = res["E_infer_unit_net_mJ"]["mean"]
    kap = {}
    for det, key in (("ph", "E_detect_unit_net_mJ"), ("adwin", "E_adwin_unit_net_mJ")):
        Ed = res[key]["mean"]
        for st, v in res["strategies"].items():
            k0, k1 = Ed / v["E_u_net_mJ_mean"], (Ed + Ei) / v["E_u_net_mJ_mean"]
            row = dict(kappa_nd0=k0, kappa_nd1=k1)
            if mcp is not None:
                q = mcp[(mcp.dataset == dataset) & (mcp.strategy == st) & (mcp.detector == det)]
                if len(q):
                    g0, g1 = float(q.kappa_star_g0.iloc[0]), float(q.kappa_star_g1.iloc[0])
                    row.update(kappa_star_g0=g0, kappa_star_g1=g1,
                               triggered_wins_nd0=dict(g0=bool(k0 < g0), g1=bool(k0 < g1)),
                               triggered_wins_nd1=dict(g0=bool(k1 < g0), g1=bool(k1 < g1)))
            kap[f"{det}/{st}"] = row
    res["kappa"] = kap
    # --- H4 part (i), registration §1: E_u(TinyOL) < E_u(head-only) — paired by seed, two-level bootstrap
    if set(s_ := res["strategies"]) >= {"head_only", "tinyol"}:
        H, Tn = (U[U.strategy == x] for x in ("head_only", "tinyol"))
        seeds = sorted(set(H.seed) & set(Tn.seed))
        gh = {k: H[H.seed == k].E_unit_net_mJ.to_numpy() for k in seeds}
        gt = {k: Tn[Tn.seed == k].E_unit_net_mJ.to_numpy() for k in seeds}
        d_b, r_b = np.empty(B_BOOT), np.empty(B_BOOT)
        for b in range(B_BOOT):
            ss = rng.choice(seeds, len(seeds))
            eh = np.concatenate([gh[k][rng.integers(0, len(gh[k]), len(gh[k]))] for k in ss]).mean()
            et = np.concatenate([gt[k][rng.integers(0, len(gt[k]), len(gt[k]))] for k in ss]).mean()
            d_b[b], r_b[b] = et - eh, et / eh
        dci = ci(d_b)
        res["H4_i"] = dict(statement="E_u(TinyOL) < E_u(head-only)", diff_tinyol_minus_head_mJ_ci=dci,
                           ratio_tinyol_over_head_ci=ci(r_b), supported=bool(dci[1] < 0),
                           status=("REPLICATION in supplementary 3-strategy sessions — NOT a re-test of H4 "
                                   "(registration §7)") if three else
                           "confirmatory on Gas (H4 as registered); on CWRU = supplementary")
    # --- H4 part (ii) / stop rule 2 — status per dataset (registration §7)
    s = res["strategies"]
    res["stop_rule_1_energy_cv"] = any(v["stop1_cv_gt_20pct"] for v in s.values())
    e = res["eta"]
    if all(v.get("eta_combined_defined") for v in e.values()) and len(e) == 2:
        stop2 = overlap(*(v["eta_combined_ci"] for v in e.values()))
    elif three and all(e.get(x, {}).get("eta_combined_defined") for x in ("head_only", "tinyol")):
        stop2 = overlap(e["head_only"]["eta_combined_ci"], e["tinyol"]["eta_combined_ci"])  # same pair as the pilot
    else:
        stop2 = True
    if dataset == "cwru":
        res["stop_rule_2"] = dict(triggered=bool(stop2), blocks_continuation=True, metric="eta_combined",
                                  status="SUPPLEMENTARY analysis added after the Gas deviation (registration §7), criteria "
                                         "declared before any CWRU Δacc / energy run — NOT the registered H4 test")
    else:
        res["stop_rule_2"] = dict(triggered=bool(stop2), blocks_continuation=False, metric="eta_combined",
                                  status="REGISTERED H4(ii) test on Gas: η_TinyOL undefined/overlapping ⇒ H4(ii) NOT "
                                         "TESTABLE / stop rule 2 TRIGGERED (known from host before measurement). "
                                         "Pilot continues for energy outputs only (decision A, registration §7).")
    res["STOP"] = bool(res["stop_rule_1_energy_cv"] or (stop2 and dataset == "cwru"))
    # --- 3-strategy sessions only (supplementary, registration §7): replay vs head-only / TinyOL,
    #     paired by seed, two-level bootstrap. Placed last so that 2-strategy analyses are unchanged.
    if three:
        res["three_strategy_note"] = ("SUPPLEMENTARY 3-strategy measurement (registration §7); H4 was tested "
                                      "on the 2-strategy pilot and is NOT re-tested here; stop rule 2 = head_only vs tinyol")
        R = U[U.strategy == "replay"]
        cmp3 = {}
        for other in ("head_only", "tinyol"):
            O = U[U.strategy == other]
            seeds = sorted(set(R.seed) & set(O.seed))
            gr = {k: R[R.seed == k].E_unit_net_mJ.to_numpy() for k in seeds}
            go = {k: O[O.seed == k].E_unit_net_mJ.to_numpy() for k in seeds}
            r_b, d_b = np.empty(B_BOOT), np.empty(B_BOOT)
            for b in range(B_BOOT):
                ss = rng.choice(seeds, len(seeds))
                er = np.concatenate([gr[k][rng.integers(0, len(gr[k]), len(gr[k]))] for k in ss]).mean()
                eo = np.concatenate([go[k][rng.integers(0, len(go[k]), len(go[k]))] for k in ss]).mean()
                r_b[b], d_b[b] = er / eo, er - eo
            cmp3[other] = dict(ratio_replay_over_other=float(R.E_unit_net_mJ.mean() / O.E_unit_net_mJ.mean()),
                               ratio_ci=ci(r_b), diff_replay_minus_other_mJ_ci=ci(d_b))
        res["replay_vs"] = cmp3
    return res


# ----------------------------------------------------------------------------- report
def f3(x):
    return "—" if x is None else f"{x:.4g}"


def write_md(res, out):
    L = [f"# ESP32-S3 pilot — merged results ({res['dataset']}, {res['n_sessions']} sessions)", ""]
    if res["synthetic"]:
        L += ["> **SYNTHETIC — NOT MEASUREMENTS.** Logs generated by tools/make_synthetic_log.py to test the pipeline.", ""]
    for i in res["sessions"]:
        L.append(f"- session {i['session']}: {i['n_samples']} INA219 samples, intervals > 1.5 T_conv: {i['gap_gt_1p5tconv']}, "
                 f"< 0.5 T_conv: {i['fast_lt_0p5tconv']}; V_bus {i['V_bus_mean']:.3f} V; P_idle {', '.join(f'{p*1e3:.1f}' for p in i['P_idle_W'])} mW "
                 f"(drift {100*i['P_idle_drift_rel']:.1f} %); P_sleep {i['P_sleep_W']*1e3:.1f} mW; max duration mismatch {i['clock']['dur_mismatch_max_us']:.0f} µs; "
                 f"low-SNR windows: {i['n_low_snr']}")
    if "acc_check" in res:
        a = res["acc_check"]
        L.append(f"- device accuracy vs host dry-run: max |difference| {a['max_abs_diff_pts']:.3f} points "
                 f"({'⚠️ > 0.1 point — flagged' if a['flag'] else 'OK'})")
    L += ["", "## Update energy (E_u, mJ per update, net idle — primary metric)", "",
          "| strategy | mean ± SD | CV | 95 % CI | gross | net sleep | between-session CV | ANOVA seed p | stop-1 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for st, v in res["strategies"].items():
        bs = "—" if v["E_u_between_session_cv"] is None else f"{100*v['E_u_between_session_cv']:.1f} %"
        L.append(f"| {st} | {v['E_u_net_mJ_mean']:.4g} ± {v['E_u_net_mJ_sd']:.2g} | {100*v['E_u_cv']:.1f} % | "
                 f"[{v['E_u_ci'][0]:.4g}; {v['E_u_ci'][1]:.4g}] | {v['E_u_gross_mJ_mean']:.4g} | {v['E_u_net_sleep_mJ_mean']:.4g} | "
                 f"{bs} | {v['anova_seed_p']:.3g}{' ⚠️' if v['seed_effect_flag'] else ''} | {v['stop1_cv_gt_20pct']} |")
    L += ["", "## Energy per sample", "",
          f"- E_i (mJ per inference sample) = {res['E_infer_unit_net_mJ']['mean']:.4g}",
          f"- E_d PH (mJ per PH step, one sample) = {res['E_detect_unit_net_mJ']['mean']:.4g}",
          f"- E_d ADWIN (mJ per sample, full window; mean window length at check time {res['adwin_mean_window_len']:.0f}) = "
          f"{res['E_adwin_unit_net_mJ']['mean']:.4g}"]
    if "adwin_check_fit" in res:
        f = res["adwin_check_fit"]
        L.append(f"- one ADWIN check: E(n) = {f['a_mJ']:.4g} + {f['b_mJ_per_sample']:.4g}·n mJ")
    L += ["", "## η (mJ per point of recovered accuracy)", "",
          "| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |", "|---|---|---|---|---|"]
    for st, v in res["eta"].items():
        eo = f"{f3(v['eta_original'])} [{v['eta_original_ci'][0]:.4g}; {v['eta_original_ci'][1]:.4g}]" if v["eta_original_defined"] else "undefined"
        if "dacc_host_pts" in v:
            hc = f"{v['dacc_host_pts']:.2f} [{v['dacc_host_ci'][0]:.2f}; {v['dacc_host_ci'][1]:.2f}]"
            ec = f"{f3(v['eta_combined'])} [{v['eta_combined_ci'][0]:.4g}; {v['eta_combined_ci'][1]:.4g}]" if v["eta_combined_defined"] else "undefined"
        else:
            hc = ec = "—"
        L.append(f"| {st} | {v['dacc_device_pts']:.2f} [{v['dacc_device_ci'][0]:.2f}; {v['dacc_device_ci'][1]:.2f}] | {eo} | {hc} | {ec} |")
    if "eta_original_paired" in res:
        p = res["eta_original_paired"]
        L.append(f"\nSecondary (original η, paired by seed): η_TinyOL/η_head-only CI {p['ratio_tinyol_over_head_ci']}; "
                 f"η_head − η_TinyOL CI {p['diff_head_minus_tinyol_ci']}")
    for tag, e in res["eta_sensitivity"].items():
        L.append(f"\nSensitivity ({tag}): " + "; ".join(
            f"{st}: original η {f3(v['eta_original'])}, combined η {f3(v.get('eta_combined'))}" for st, v in e.items()))
    L += ["", "## κ = E_d / E_u vs κ* (Theorem 3)", "", "| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ | triggered cheaper (n_d 0; γ 0/1) |",
          "|---|---|---|---|---|---|"]
    for k, v in res["kappa"].items():
        tw = v.get("triggered_wins_nd0")
        L.append(f"| {k} | {v['kappa_nd0']:.3g} | {v['kappa_nd1']:.3g} | {f3(v.get('kappa_star_g0'))} | {f3(v.get('kappa_star_g1'))} | "
                 f"{'—' if tw is None else str(tw['g0']) + ' / ' + str(tw['g1'])} |")
    if "H4_i" in res:
        h = res["H4_i"]
        if "replay_vs" in res:
            L += ["", "## E_u(TinyOL) vs E_u(head-only) — REPLICATION, NOT a re-test of H4 (H4 was tested on the 2-strategy pilot)",
                  f"Same direction as the pilot: {'yes' if h['supported'] else 'NO'}. "
                  f"E_u,TinyOL − E_u,head-only 95 % CI {[round(x, 4) for x in h['diff_tinyol_minus_head_mJ_ci']]} mJ; ratio CI "
                  f"{[round(x, 4) for x in h['ratio_tinyol_over_head_ci']]} (bootstrap paired by seed)."]
    if "H4_i" in res and "replay_vs" not in res:
        L += ["", f"## H4 part (i): E_u(TinyOL) < E_u(head-only) — {'**SUPPORTED**' if h['supported'] else '**NOT supported**'}",
              f"E_u,TinyOL − E_u,head-only 95 % CI {[round(x, 4) for x in h['diff_tinyol_minus_head_mJ_ci']]} mJ; ratio CI "
              f"{[round(x, 4) for x in h['ratio_tinyol_over_head_ci']]} (bootstrap paired by seed). "
              + ("**Registered** test (Gas)." if res["dataset"] == "gas" else "CWRU: **supplementary analysis**, not a registered test.")]
    s2 = res["stop_rule_2"]
    if res["dataset"] == "gas":
        s2txt = (f"{s2['triggered']} — **registered H4 part (ii) on Gas: NOT TESTABLE** (η_TinyOL undefined / CIs overlap; "
                 "known from the host before measurement). Does not block the energy outputs (decision A).")
    else:
        s2txt = (f"{s2['triggered']} — combined CWRU η: CIs overlap / undefined. **CWRU is a supplementary analysis after the deviation, "
                 "declared before measurement — not the registered H4 test.**")
    if "replay_vs" in res:
        s2txt = (f"{s2['triggered']} (head-only / TinyOL pair, combined η; supplementary 3-strategy measurement — for comparison "
                 "with the pilot only, not an H4 test)")
    L += ["", f"**Stop-1 (CV E_u > 20 %)**: {res['stop_rule_1_energy_cv']} · **Stop-2**: {s2txt}"
          f" → **{'STOP' if res['STOP'] else 'CONTINUE'}** (energy measurement)"]
    if "replay_vs" in res:
        L += ["", "## Replay vs the other two strategies (supplementary 3-strategy measurement, registration §7)", "",
              res["three_strategy_note"], ""]
        for o, v in res["replay_vs"].items():
            L.append(f"- E_u,replay / E_u,{o} = {v['ratio_replay_over_other']:.4g}, CI 95 % {[round(x, 4) for x in v['ratio_ci']]}; "
                     f"difference CI {[round(x, 4) for x in v['diff_replay_minus_other_mJ_ci']]} mJ")
    open(os.path.join(out, "summary.md"), "w").write("\n".join(L) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--rshunt", type=float, default=0.1, help="effective shunt resistance (calibrate_shunt.py)")
    ap.add_argument("--ioffset", type=float, default=0.0, help="current offset in A (calibrate_shunt.py)")
    ap.add_argument("--expected", default=None, help="host dry-run expected accuracies (default by dataset)")
    ap.add_argument("--dacc-host", dest="dacc_host", default=None, help="host extended Δacc CSV (default by dataset)")
    ap.add_argument("--model-params", dest="model_params", default=None, help="model_check_params_from_replay.csv")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    parts, infos = [], []
    for i, p in enumerate(a.logs):
        X, info = merge_session(p, a.rshunt, a.ioffset, i)
        parts.append(X)
        infos.append(info)
    if any(i["synthetic"] for i in infos) and "05_measurements" in os.path.abspath(a.out):
        sys.exit("refusing to write a SYNTHETIC log into 05_measurements/")
    if len({i["dataset"] for i in infos}) != 1:
        sys.exit("all sessions must be the same dataset")
    X = pd.concat(parts, ignore_index=True)
    X.to_csv(os.path.join(a.out, "phases.csv"), index=False)
    res = analyse(X, infos, a)
    res.update(rshunt=a.rshunt, ioffset=a.ioffset)
    json.dump(res, open(os.path.join(a.out, "summary.json"), "w"), indent=2, default=float)
    write_md(res, a.out)
    print(open(os.path.join(a.out, "summary.md")).read())


if __name__ == "__main__":
    main()
