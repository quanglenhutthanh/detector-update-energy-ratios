"""Orin — per-block energies of the official Orin sessions, then the SAME statistics as the ESP32-S3 pilot
(the statistics code is imported from ../esp32s3/tools/merge_logs.py: analyse(), unchanged).

Written AFTER seeing the log FORMAT and the structural checks (check_orin_session.py), BEFORE any
energy number of an Orin session was computed (registration §7, rows on the Orin specification and the Orin analysis script).

usage: python3 merge_orin.py --out <dir> <prefix_s1> <prefix_s2> <prefix_s3> [--esp32 <summary.json>]
       (<prefix> = path without ".events.log" / ".power.csv")
outputs: <dir>/phases.csv, <dir>/summary.json, <dir>/summary.md

Definitions (same as ESP32-S3 wherever the hardware allows; every Orin-specific choice is listed here):
  clock         = one clock for events, markers and power reads (CLOCK_MONOTONIC - t0); no clock fit needed
  window        = marker interval (M lines, per bit), sync pulse removed, matched in order to the EV lines
  P(t)          = mV * mA of the same read (hwmon sysfs); sample time = read time (no T_conv/2 shift: the
                  INA3221 averaging window on this board is not documented in the log; blocks are >= 3.8 s)
  primary       = channel whose label contains "VDD_IN", else channel 0 (registration)
  E_gross       = integral of P over the window (trapezoid, linear interpolation at the edges)   [as ESP32]
  P_idle(block) = MEDIAN of P over [t0 + 0.4 s; t1 - 0.1 s] of each IDLE block                    [as ESP32]
  E_net,idle    = E_gross - P_idle(t_mid) * duration, P_idle(t) linear in time between IDLE blocks (PRIMARY)
  E_net,sleep   = E_gross - P_sleep * duration (secondary; on Orin "sleep" is a plain rest, not light-sleep)
  unit energy   = E / N
  warm-up runs (warmup = 1) excluded; dry sessions are never read by this script
Orin-specific, declared before computing:
  LSB           = smallest positive step between distinct current values of the primary channel in the session;
                  P_LSB = V_mean * LSB; low_snr <=> (P_block - P_idle) < 10 * P_LSB  (same rule as ESP32, x10 LSB)
  u_quant       = P_LSB / sqrt(12) * duration / sqrt(n distinct sensor updates in the block) / N
  sensitivity   = E_net with P_idle = MEAN instead of median (the median of a coarsely quantised signal moves in
                  LSB steps); reported next to the primary number, never replaces it
  other rails   = every other channel whose label starts with "VDD" gets the same per-block computation; reported only
Status (registration): supplementary, second device tier. No stop rule, no re-test of H1-H4, never pooled with
  ESP32-S3; the two devices are compared only through within-device ratios.
"""
import argparse
import json
import os
import sys
import types

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "esp32s3", "tools"))
import merge_logs as ML  # noqa: E402  (statistics: analyse, boot2, ci)

PHASE_BIT = ML.PHASE_BIT


def read_events(prefix):
    M, ev, hdr, sync, kinds = [], [], [], None, {}
    with open(prefix + ".events.log", errors="replace") as f:
        for line in f:
            p = line.rstrip("\n").split(",")
            try:
                if p[0] == "M":
                    M.append((int(p[1]), int(p[2]), int(p[3])))
                elif p[0] == "D":
                    k = p[2]
                    kinds[k] = kinds.get(k, 0) + 1
                    if k in ("HDRO", "HDR", "HDR3"):
                        hdr.append(",".join(p[2:]))
                    elif k == "SYNC":
                        sync = int(p[3])
                    elif k == "EV":
                        ev.append(dict(t_log=int(p[1]) * 1e-6, strategy=p[3], seed=int(p[4]), rep=int(p[5]), phase=p[6],
                                       t0=int(p[7]) * 1e-6, t1=int(p[8]) * 1e-6, N=int(p[9]), acc_pre=float(p[10]),
                                       acc_post=float(p[11]), warmup=int(p[12]), extra=float(p[13])))
            except (ValueError, IndexError):
                continue
    return M, pd.DataFrame(ev), hdr, sync, kinds


def intervals(M, sync):
    out, rise = {b: [] for b in range(4)}, {}
    for t, b, lv in M:
        if lv == 1:
            rise[b] = t
        elif b in rise:
            out[b].append((rise.pop(b) * 1e-6, t * 1e-6))
    if sync is not None:
        for b in range(4):
            out[b] = [iv for iv in out[b] if iv[0] > sync * 1e-6 + 1e-4]
    return out


def read_power(prefix):
    labels = {}
    with open(prefix + ".power.csv") as f:
        for line in f:
            if not line.startswith("#"):
                break
            if line.startswith("#ch,"):
                p = line.strip().split(",")
                labels[int(p[1])] = p[2]
    df = pd.read_csv(prefix + ".power.csv", comment="#", header=None, names=["t", "ch", "mV", "mA"])
    ch = {}
    for c, g in df.groupby("ch"):
        t = g.t.to_numpy(float) * 1e-6
        mv, ma = g.mV.to_numpy(float), g.mA.to_numpy(float)
        chg = np.concatenate([[True], (mv[1:] != mv[:-1]) | (ma[1:] != ma[:-1])])
        ch[int(c)] = dict(t=t, P=mv * ma * 1e-6, V=mv * 1e-3, mA=ma, t_chg=t[chg])
    return labels, ch


def blocks_for_channel(ev, iv, c):
    """per-block energies of one channel -> DataFrame (same columns as merge_logs.merge_session)"""
    ts, P, V = c["t"], c["P"], c["V"]
    rows = []
    for bit in range(4):
        e = ev[ev.phase.map(PHASE_BIT) == bit].sort_values("t_log").reset_index(drop=True)
        w = iv[bit]
        if len(e) != len(w):
            raise RuntimeError(f"bit {bit}: {len(e)} events vs {len(w)} marker windows")
        for k, r in e.iterrows():
            a, b = w[k]
            Eg, n = ML.energy(ts, P, a, b)
            m = (ts > a) & (ts < b)
            nu = int(np.searchsorted(c["t_chg"], b) - np.searchsorted(c["t_chg"], a))
            rows.append(dict(r, t_rise=a, t_fall=b, dur_s=b - a, dur_dut_s=r.t1 - r.t0, E_gross_J=Eg, n_samples=n,
                             n_updates=nu, P_mean_W=float(P[m].mean()) if n else np.nan,
                             V_mean=float(V[m].mean()) if n else np.nan))
    X = pd.DataFrame(rows)
    base = []
    for _, r in ev[ev.phase.isin(("idle", "sleep"))].iterrows():
        lo = r.t0 + (0.4 if r.phase == "idle" else 0.1)
        hi = r.t1 - 0.1
        m = (ts > lo) & (ts < hi)
        base.append(dict(kind=r.phase, t_mid=(lo + hi) / 2, P_W=float(np.median(P[m])) if m.sum() else np.nan,
                         P_mean_W=float(P[m].mean()) if m.sum() else np.nan, n=int(m.sum())))
    base = pd.DataFrame(base)
    bi = base[(base.kind == "idle") & base.P_W.notna()].sort_values("t_mid")
    bs = base[(base.kind == "sleep") & base.P_W.notna()]
    P_sleep = float(bs.P_W.mean()) if len(bs) else np.nan
    mid = (X.t_rise + X.t_fall) / 2
    X["P_idle_W"] = np.interp(mid, bi.t_mid, bi.P_W)
    X["P_idle_mean_W"] = np.interp(mid, bi.t_mid, bi.P_mean_W)
    X["E_net_J"] = X.E_gross_J - X.P_idle_W * X.dur_s
    X["E_net_idlemean_J"] = X.E_gross_J - X.P_idle_mean_W * X.dur_s
    X["E_net_sleep_J"] = X.E_gross_J - P_sleep * X.dur_s
    for col, src in (("E_unit_net_mJ", "E_net_J"), ("E_unit_gross_mJ", "E_gross_J"),
                     ("E_unit_net_sleep_mJ", "E_net_sleep_J"), ("E_unit_net_idlemean_mJ", "E_net_idlemean_J")):
        X[col] = 1e3 * X[src] / X.N
    u = np.unique(c["mA"])
    lsb_A = float(np.diff(u).min()) * 1e-3 if len(u) > 1 else np.nan
    lsb_P = X.V_mean * lsb_A
    X["low_snr"] = (X.P_mean_W - X.P_idle_W) < 10 * lsb_P
    X["u_quant_mJ_unit"] = 1e3 * lsb_P / np.sqrt(12) * X.dur_s / np.sqrt(X.n_updates.clip(lower=1)) / X.N
    return X, bi, P_sleep, lsb_A


def merge_session(prefix, sid):
    M, ev, hdr, sync, kinds = read_events(prefix)
    labels, ch = read_power(prefix)
    fake = any("fake=1" in h for h in hdr)
    dataset = ML.hdr_field(hdr, "dataset", "gas")
    prim = next((c for c, l in sorted(labels.items()) if "VDD_IN" in l), 0)
    iv = intervals(M, sync)
    X, bi, P_sleep, lsb_A = blocks_for_channel(ev, iv, ch[prim])
    X["session"], X["dataset"] = sid, dataset
    marked = X.phase.isin(PHASE_BIT)
    dt = np.diff(ch[prim]["t"])
    info = dict(log=os.path.basename(prefix), session=sid, dataset=dataset, synthetic=fake,
                primary_channel=prim, primary_label=labels.get(prim, "?"), n_reads=int(len(ch[prim]["t"])),
                read_period_median_us=float(np.median(dt) * 1e6), read_gap_max_us=float(dt.max() * 1e6),
                current_lsb_mA=lsb_A * 1e3, V_mean=float(ch[prim]["V"].mean()),
                V_range=[float(ch[prim]["V"].min()), float(ch[prim]["V"].max())],
                P_idle_W=bi.P_W.tolist(), P_idle_mean_W=bi.P_mean_W.tolist(),
                P_idle_drift_rel=float((bi.P_W.max() - bi.P_W.min()) / bi.P_W.mean()), P_sleep_W=P_sleep,
                updates_per_block_min=int(X[marked].n_updates.min()), updates_per_block_median=float(X[marked].n_updates.median()),
                dur_mismatch_max_us=float(1e6 * np.abs(X.dur_s - X.dur_dut_s).max()), n_low_snr=int(X.low_snr.sum()),
                n_blocks=int(len(X)), line_kinds=kinds)
    other = {}
    for c, l in sorted(labels.items()):
        if c != prim and l.startswith("VDD"):
            Y, bi2, _, _ = blocks_for_channel(ev, iv, ch[c])
            Y["session"], Y["channel"] = sid, l
            other[l] = (Y, float(bi2.P_W.mean()))
    return X, info, other


def write_md(res, out):
    ds = res["dataset"]
    L = [f"# Orin Nano — per-block energy ({ds}, {res['n_sessions']} official sessions)", "",
         "> **Status (registration §7):** supplementary analysis, second device tier. No stopping conditions, "
         "no re-test of H1–H4, not pooled with ESP32-S3 numbers; the two devices are compared only through within-device ratios. "
         "Results are tied to the machine state during measurement.", ""]
    if res["synthetic"]:
        L += ["> **FAKE SENSOR — NOT MEASUREMENTS.**", ""]
    for i in res["sessions"]:
        pi = np.array(i["P_idle_W"]) * 1e3
        L.append(f"- session {i['session'] + 1}: channel {i['primary_label']}, {i['n_reads']} reads (period {i['read_period_median_us']:.0f} µs, "
                 f"largest gap {i['read_gap_max_us']:.0f} µs); V {i['V_mean']:.3f} V; current step {i['current_lsb_mA']:.0f} mA; "
                 f"P_idle {pi.min():.0f}–{pi.max():.0f} mW (mean {pi.mean():.0f}, drift {100 * i['P_idle_drift_rel']:.1f} %); "
                 f"P_sleep {i['P_sleep_W'] * 1e3:.0f} mW; sensor updates per block: min {i['updates_per_block_min']}, median "
                 f"{i['updates_per_block_median']:.0f}; low-SNR blocks (P_block − P_idle < 10 steps): {i['n_low_snr']} of {i['n_blocks']}")
    if "acc_check" in res:
        L.append(f"- device vs host accuracy: max |difference| {res['acc_check']['max_abs_diff_pts']:.3f} points")
    L += ["", "## Update energy E_u (mJ per update; net idle = primary metric)", "",
          "| strategy | mean ± SD | CV | 95 % CI | gross | net (idle = mean, sensitivity) | between-session CV | quantisation uncertainty (median) | low-SNR blocks |",
          "|---|---|---|---|---|---|---|---|---|"]
    for st, v in res["strategies"].items():
        bs = "—" if v["E_u_between_session_cv"] is None else f"{100 * v['E_u_between_session_cv']:.1f} %"
        L.append(f"| {st} | {v['E_u_net_mJ_mean']:.4g} ± {v['E_u_net_mJ_sd']:.2g} | {100 * v['E_u_cv']:.1f} % | "
                 f"[{v['E_u_ci'][0]:.4g}; {v['E_u_ci'][1]:.4g}] | {v['E_u_gross_mJ_mean']:.4g} | {v['E_u_net_idlemean_mJ_mean']:.4g} | {bs} | "
                 f"{v['u_quant_mJ_median']:.2g} | {v['n_low_snr']} of {v['n']} |")
    L += ["", "## Energy per sample (net idle)", "",
          f"- E_i (mJ per inference sample) = {res['E_infer_unit_net_mJ']['mean']:.4g}, CI {[float(f'{x:.4g}') for x in res['E_infer_unit_net_mJ']['ci']]}",
          f"- E_d PH (mJ per step) = {res['E_detect_unit_net_mJ']['mean']:.4g}, CI {[float(f'{x:.4g}') for x in res['E_detect_unit_net_mJ']['ci']]}",
          f"- E_d ADWIN (mJ per sample; mean window at check time {res['adwin_mean_window_len']:.0f}) = {res['E_adwin_unit_net_mJ']['mean']:.4g}, "
          f"CI {[float(f'{x:.4g}') for x in res['E_adwin_unit_net_mJ']['ci']]}"]
    if "adwin_check_fit" in res:
        f = res["adwin_check_fit"]
        L.append(f"- one ADWIN check: E(n) = {f['a_mJ']:.4g} + {f['b_mJ_per_sample']:.4g}·n mJ")
    L += ["", "## Within-device ratios (bootstrap paired by seed)", ""]
    h = res["tinyol_vs_head_only"]
    L.append(f"- E_u,TinyOL / E_u,head-only: CI 95 % {[round(x, 4) for x in h['ratio_tinyol_over_head_ci']]}")
    for o, v in res.get("replay_vs", {}).items():
        L.append(f"- E_u,replay / E_u,{o} = {v['ratio_replay_over_other']:.4g}, CI 95 % {[round(x, 4) for x in v['ratio_ci']]}")
    L += ["", "## η (mJ per point of recovered accuracy) — reported only", "",
          "| strategy | device Δacc [CI] | original η [CI] | extended host Δacc [CI] | combined η [CI] |", "|---|---|---|---|---|"]
    for st, v in res["eta"].items():
        eo = f"{ML.f3(v['eta_original'])} [{v['eta_original_ci'][0]:.4g}; {v['eta_original_ci'][1]:.4g}]" if v["eta_original_defined"] else "undefined"
        if "dacc_host_pts" in v:
            hc = f"{v['dacc_host_pts']:.2f} [{v['dacc_host_ci'][0]:.2f}; {v['dacc_host_ci'][1]:.2f}]"
            ec = f"{ML.f3(v['eta_combined'])} [{v['eta_combined_ci'][0]:.4g}; {v['eta_combined_ci'][1]:.4g}]" if v["eta_combined_defined"] else "undefined"
        else:
            hc = ec = "—"
        L.append(f"| {st} | {v['dacc_device_pts']:.2f} [{v['dacc_device_ci'][0]:.2f}; {v['dacc_device_ci'][1]:.2f}] | {eo} | {hc} | {ec} |")
    L += ["", "## κ = E_d / E_u (n_d = 0 primary; n_d = 1 includes E_i) and the model κ*", "",
          "| detector / strategy | κ (n_d = 0) | κ (n_d = 1) | κ*₀ | κ*₁ |", "|---|---|---|---|---|"]
    for k, v in res["kappa"].items():
        L.append(f"| {k} | {v['kappa_nd0']:.3g} | {v['kappa_nd1']:.3g} | {ML.f3(v.get('kappa_star_g0'))} | {ML.f3(v.get('kappa_star_g1'))} |")
    if res.get("esp32"):
        L += ["", "## Comparison with ESP32-S3 — within-device ratios only", "", "| ratio | Orin Nano | ESP32-S3 |", "|---|---|---|"]
        for k, (a, b) in res["esp32"]["ratios"].items():
            L.append(f"| {k} | {a:.4g} | {b:.4g} |")
    if res.get("other_rails"):
        L += ["", "## Other channels (reported alongside, same computation)", "", "| channel | mean P_idle (mW) | E_u net head_only | E_u net tinyol | E_u net replay | E_i net |", "|---|---|---|---|---|---|"]
        for l, v in res["other_rails"].items():
            L.append(f"| {l} | {v['P_idle_mean_mW']:.0f} | {v['E_u_net_mJ'].get('head_only', float('nan')):.4g} | {v['E_u_net_mJ'].get('tinyol', float('nan')):.4g} | "
                     f"{v['E_u_net_mJ'].get('replay', float('nan')):.4g} | {v['E_i_net_mJ']:.4g} |")
    open(os.path.join(out, "summary.md"), "w").write("\n".join(L) + "\n")


def ratios(res):
    s = res["strategies"]
    Eu = {k: v["E_u_net_mJ_mean"] for k, v in s.items()}
    r = {"E_u replay / head_only": Eu["replay"] / Eu["head_only"], "E_u tinyol / head_only": Eu["tinyol"] / Eu["head_only"],
         "E_u replay / tinyol": Eu["replay"] / Eu["tinyol"], "E_i / E_u head_only": res["E_infer_unit_net_mJ"]["mean"] / Eu["head_only"]}
    for k, v in res["kappa"].items():
        r[f"κ(n_d=0) {k}"] = v["kappa_nd0"]
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prefixes", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--esp32", default=None, help="summary.json of the ESP32-S3 3-strategy sessions (ratios only)")
    a = ap.parse_args()
    parts, infos, others = [], [], {}
    for i, p in enumerate(a.prefixes):
        if "_dry" in os.path.basename(p):
            sys.exit("dry sessions are not analysed (registration)")
        X, info, other = merge_session(p, i)
        parts.append(X)
        infos.append(info)
        for l, (Y, pid) in other.items():
            others.setdefault(l, []).append((Y, pid))
    if any(i["synthetic"] for i in infos) and "05_measurements" in os.path.abspath(a.out):
        sys.exit("refusing to write FAKE-sensor results into 05_measurements/")
    if len({i["dataset"] for i in infos}) != 1:
        sys.exit("all sessions must be the same dataset")
    os.makedirs(a.out, exist_ok=True)
    X = pd.concat(parts, ignore_index=True)
    X.to_csv(os.path.join(a.out, "phases.csv"), index=False)
    res = ML.analyse(X, infos, types.SimpleNamespace(expected=None, dacc_host=None, model_params=None))
    # Orin status: no stop rule, no H4 test (registration) -> drop / rename the ESP32 pilot labels
    for k in ("stop_rule_1_energy_cv", "stop_rule_2", "STOP", "three_strategy_note"):
        res.pop(k, None)
    h = res.pop("H4_i", {})
    res["tinyol_vs_head_only"] = dict(diff_tinyol_minus_head_mJ_ci=h.get("diff_tinyol_minus_head_mJ_ci"),
                                      ratio_tinyol_over_head_ci=h.get("ratio_tinyol_over_head_ci"))
    U = X[(X.warmup == 0) & (X.phase == "update")]
    for st, v in res["strategies"].items():
        v.pop("stop1_cv_gt_20pct", None)
        v["E_u_net_idlemean_mJ_mean"] = float(U[U.strategy == st].E_unit_net_idlemean_mJ.mean())
    for v in res["kappa"].values():
        v.pop("triggered_wins_nd0", None)
        v.pop("triggered_wins_nd1", None)
    res["status"] = "supplementary, second device tier; no stop rule; not a re-test of H1-H4; not pooled with ESP32-S3"
    res["other_rails"] = {}
    for l, lst in others.items():
        Y = pd.concat([y for y, _ in lst], ignore_index=True)
        Y = Y[Y.warmup == 0]
        res["other_rails"][l] = dict(P_idle_mean_mW=float(np.mean([p for _, p in lst]) * 1e3),
                                     E_u_net_mJ={st: float(g.E_unit_net_mJ.mean()) for st, g in Y[Y.phase == "update"].groupby("strategy")},
                                     E_i_net_mJ=float(Y[Y.phase == "infer"].E_unit_net_mJ.mean()))
    if a.esp32 and os.path.exists(a.esp32):
        e = json.load(open(a.esp32))
        ro, re_ = ratios(res), ratios(e)
        res["esp32"] = dict(source=os.path.relpath(a.esp32, a.out), ratios={k: (ro[k], re_[k]) for k in ro if k in re_})
    json.dump(res, open(os.path.join(a.out, "summary.json"), "w"), indent=2, default=float)
    write_md(res, a.out)
    print(open(os.path.join(a.out, "summary.md")).read())


if __name__ == "__main__":
    main()
