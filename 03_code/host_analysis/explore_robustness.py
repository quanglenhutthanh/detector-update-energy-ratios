#!/usr/bin/env python3
"""EXPLORATORY analyses added after all the data (registration §7).

T1  bootstrap CI of kappa* (= 1/theta_gamma - alpha - lambda, as in aggregate.py) over replay seeds
T2  kappa as a function of the ADWIN window length n, from the measured adwin_n blocks
T3  net energy budget per 1000 samples on the ESP32-S3
plus, reported without new computation: source-domain retention (declared exploratory in registration §7)

Read-only on 05_measurements/ and results/; writes results/explore_robustness.json only.
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../.."))
RES = os.path.join(HERE, "results")
E2 = os.path.join(ROOT, "05_measurements/esp32s3_sessions")
OR = os.path.join(ROOT, "05_measurements/orin_sessions")
DS = ["gas", "cwru"]
STRAT = ["head_only", "tinyol", "replay"]
B = 10000
CLOCK = 32  # ODCL_ADWIN_CLOCK: one check every 32 samples


def kstar(x, lam):
    """same estimator as aggregate.py lines 79-93, on a subset of seeds"""
    delays = [v for s in x.delays for v in json.loads(s)]
    got = np.array([v for v in delays if v is not None], float) + 0.5
    if len(got) == 0:
        return np.nan, np.nan
    alpha = x.extra_alarms.sum() / (len(x) * x.n_stream.iloc[0])
    th0 = 2 * got.mean()
    th1 = np.sqrt(3 * np.mean(got ** 2))
    return 1 / th0 - alpha - lam, 1 / th1 - alpha - lam


def t1():
    d = pd.read_csv(os.path.join(RES, "replay_summary.csv"))
    out = {}
    rng = np.random.default_rng(0)
    for (ds, st, po), x in d[d.policy.isin(["adwin", "ph"])].groupby(["dataset", "strategy", "policy"]):
        lam = len(json.loads(x.delays.iloc[0])) / x.n_stream.iloc[0]
        k0, k1 = kstar(x, lam)
        seeds = x.seed.values
        bs = []
        for _ in range(B):
            pick = rng.choice(seeds, len(seeds), replace=True)
            xs = pd.concat([x[x.seed == s] for s in pick])
            bs.append(kstar(xs, lam))
        bs = np.array(bs)
        ok = ~np.isnan(bs[:, 0])
        out[f"{ds}/{po}/{st}"] = dict(
            kappa_star_g0=k0, kappa_star_g1=k1, n_seeds=int(len(seeds)), lam=lam,
            g0_ci=np.percentile(bs[ok, 0], [2.5, 97.5]).tolist(),
            g1_ci=np.percentile(bs[ok, 1], [2.5, 97.5]).tolist(),
            frac_evaluable=float(ok.mean()))
    return out


def t2():
    out = {}
    for dev, base in [("esp", E2), ("orin", OR)]:
        for ds in DS:
            p = pd.read_csv(os.path.join(base, f"{ds}3/phases.csv"))
            j = json.load(open(os.path.join(base, f"{ds}3/summary.json")))
            eu = j["strategies"]["tinyol"]["E_u_net_mJ_mean"]
            a = p[(p.phase == "adwin_n") & (p.warmup == 0)]
            rows = {}
            for n, g in a.groupby("extra"):
                e = g.E_unit_net_mJ.mean()
                rows[str(int(n))] = dict(E_check_mJ=e, n_blocks=int(len(g)),
                                         E_per_sample_mJ=e / CLOCK, kappa_tinyol=e / CLOCK / eu)
            out[f"{dev}/{ds}"] = dict(windows=rows, E_u_tinyol_mJ=eu,
                                      kappa_measured_tinyol=j["kappa"]["adwin/tinyol"]["kappa_nd0"],
                                      mean_window_measured=j.get("adwin_mean_window_len"))
    return out


def t3():
    d = pd.read_csv(os.path.join(RES, "replay_summary.csv"))
    out = {}
    for ds in DS:
        j = json.load(open(os.path.join(E2, f"{ds}3/summary.json")))
        ei = j["E_infer_unit_net_mJ"]["mean"]
        eph = j["E_detect_unit_net_mJ"]["mean"]
        ead = j["E_adwin_unit_net_mJ"]["mean"]
        for st in STRAT:
            eu = j["strategies"][st]["E_u_net_mJ_mean"]
            r = {}
            for po in ["ph", "adwin", "periodic500"]:
                x = d[(d.dataset == ds) & (d.strategy == st) & (d.policy == po)]
                r[po] = float((x.n_updates / x.n_stream).median())
            out[f"{ds}/{st}"] = dict(
                infer=1000 * ei, ph=1000 * eph, adwin=1000 * ead,
                upd_ph=1000 * eu * r["ph"], upd_adwin=1000 * eu * r["adwin"],
                upd_periodic500=1000 * eu * r["periodic500"], rates=r)
    return out


def retention():
    out = {}
    rng = np.random.default_rng(0)
    for ds, f in [("gas", "dacc_src_retention.csv"), ("cwru", "dacc_src_retention_cwru.csv")]:
        x = pd.read_csv(os.path.join(RES, f))
        res = {"pre": float(x.groupby("seed").acc_src_pre.mean().mean())}
        for st in STRAT:
            per_seed = x.groupby("seed")[f"acc_src_post_{st}"].mean().values
            d_seed = (x[f"acc_src_post_{st}"] - x.acc_src_pre).groupby(x.seed).mean().values
            bs = rng.choice(d_seed, (B, len(d_seed)), replace=True).mean(1)
            res[st] = dict(post=float(per_seed.mean()), delta=float(d_seed.mean()),
                           delta_ci=np.percentile(bs, [2.5, 97.5]).tolist())
        res["n_seeds"] = int(x.seed.nunique())
        res["n_src_eval_median"] = float(x.n_src_eval.median())
        out[ds] = res
    return out


def main():
    res = dict(T1_kappa_star_ci=t1(), T2_kappa_by_window=t2(), T3_budget_per_1000=t3(),
               source_retention=retention())
    with open(os.path.join(RES, "explore_robustness.json"), "w") as f:
        json.dump(res, f, indent=1, default=float)
    print(json.dumps(res, indent=1, default=float)[:6000])


if __name__ == "__main__":
    main()
