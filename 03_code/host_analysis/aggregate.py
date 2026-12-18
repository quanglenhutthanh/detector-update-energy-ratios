"""aggregate replay results: median + IQR, bootstrap CI over seeds, H3 verdict,
and replay-based estimates of the break-even model parameters (lambda, K~, alpha, theta_0, kappa*).

usage: python3 aggregate.py [--exclude-seeds 1]   (exclusion = sensitivity analysis only, registration §6)
"""
import argparse
import json
import os
import numpy as np
import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
PERIODS = [200, 500, 1000, 2000]


def boot_ci(x, B=10000, seed=0):
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    m = rng.choice(x, (B, len(x)), replace=True).mean(1)
    return np.percentile(m, [2.5, 97.5])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exclude-seeds", default="")
    a = ap.parse_args()
    ex = [int(s) for s in a.exclude_seeds.split(",") if s]
    tag = ("_excl" + "-".join(map(str, ex))) if ex else ""
    d = pd.read_csv(os.path.join(OUT, "replay_summary.csv"))
    d = d[~d.seed.isin(ex)]
    g = d.groupby(["dataset", "strategy", "policy"])
    rows = []
    for (ds, st, po), x in g:
        lo, hi = boot_ci(x.mean_acc)
        rows.append(dict(dataset=ds, strategy=st, policy=po, n_seeds=len(x),
                         acc_median=x.mean_acc.median(), acc_q1=x.mean_acc.quantile(.25),
                         acc_q3=x.mean_acc.quantile(.75), acc_mean=x.mean_acc.mean(), acc_ci_lo=lo, acc_ci_hi=hi,
                         upd_median=x.n_updates.median(), upd_min=x.n_updates.min(), upd_max=x.n_updates.max(),
                         extra_alarms_median=x.extra_alarms.median(),
                         update_macs=int(x.update_macs.iloc[0]), infer_macs=int(x.infer_macs.iloc[0])))
    T = pd.DataFrame(rows)
    order = {p: i for i, p in enumerate(["none"] + [f"periodic{t}" for t in PERIODS] + ["adwin", "ph", "oracle"])}
    T["o"] = T.policy.map(order)
    T = T.sort_values(["dataset", "strategy", "o"]).drop(columns="o")
    T.to_csv(os.path.join(OUT, f"replay_table{tag}.csv"), index=False)

    # ---------------- H3: detector acc >= cheapest periodic with >= as many updates
    h3 = []
    for (ds, st), x in T.groupby(["dataset", "strategy"]):
        per = x[x.policy.str.startswith("periodic")]
        res = {}
        for det in ("adwin", "ph"):
            r = x[x.policy == det].iloc[0]
            cand = per[per.upd_median >= r.upd_median].sort_values("upd_median")
            if len(cand) == 0:
                res[det] = dict(pass_=False, why="no periodic with >= updates")
                continue
            c = cand.iloc[0]
            # paired by seed
            dd = d[(d.dataset == ds) & (d.strategy == st)]
            a_det = dd[dd.policy == det].set_index("seed").mean_acc
            a_per = dd[dd.policy == c.policy].set_index("seed").mean_acc
            diff = (a_det - a_per).dropna()
            lo, hi = boot_ci(diff)
            res[det] = dict(pass_=bool(r.acc_median >= c.acc_median), vs=c.policy,
                            det_upd=r.upd_median, per_upd=c.upd_median,
                            det_acc=r.acc_median, per_acc=c.acc_median,
                            paired_diff_mean=float(diff.mean()), diff_ci=[float(lo), float(hi)])
        h3.append(dict(dataset=ds, strategy=st, adwin=res["adwin"], ph=res["ph"],
                       any_pass=res["adwin"]["pass_"] or res["ph"]["pass_"]))
    verdict = {}
    for ds in T.dataset.unique():
        k = sum(r["any_pass"] for r in h3 if r["dataset"] == ds)
        verdict[ds] = dict(strategies_passing=k, of=3, pass_=k >= 2)
    h3_pass = any(v["pass_"] for v in verdict.values())  # rejected only if fails on BOTH datasets

    # ---------------- model parameters from replay (detector runs once per labelled sample => f_d = 1/sample)
    theo = []
    for (ds, st, po), x in d[d.policy.isin(["adwin", "ph"])].groupby(["dataset", "strategy", "policy"]):
        delays = [v for s in x.delays for v in json.loads(s)]
        n_drift = len(json.loads(x.delays.iloc[0]))
        got = [v for v in delays if v is not None]
        miss = 1 - len(got) / len(delays)
        n = x.n_stream.iloc[0]
        lam = n_drift / n
        Kt = np.array(got, float) + 0.5          # continuous delay in detector runs (grid phase)
        theta0 = 2 * Kt.mean() if len(Kt) else np.nan
        theta1 = np.sqrt(3 * np.mean(Kt ** 2)) if len(Kt) else np.nan
        alpha = x.extra_alarms.sum() / (len(x) * n)   # extra alarms per detector run (upper bound on false alarms)
        theo.append(dict(dataset=ds, strategy=st, detector=po, lam_per_sample=lam, miss_rate=miss,
                         K_mean=Kt.mean() if len(Kt) else np.nan, K_median=np.median(Kt) if len(Kt) else np.nan,
                         alpha_per_run=alpha, theta0=theta0, theta1=theta1,
                         kappa_star_g0=1 / theta0 - alpha - lam if len(Kt) else np.nan,
                         kappa_star_g1=1 / theta1 - alpha - lam if len(Kt) else np.nan))
    TH = pd.DataFrame(theo)
    TH.to_csv(os.path.join(OUT, f"model_check_params_from_replay{tag}.csv"), index=False)
    json.dump(dict(H3=h3, H3_verdict_per_dataset=verdict, H3_pass=h3_pass, excluded_seeds=ex),
              open(os.path.join(OUT, f"h3_verdict{tag}.json"), "w"), indent=2, default=float)

    pd.set_option("display.width", 250)
    print(T[["dataset", "strategy", "policy", "n_seeds", "acc_median", "acc_q1", "acc_q3", "acc_ci_lo", "acc_ci_hi",
             "upd_median", "extra_alarms_median"]].round(4).to_string(index=False))
    print()
    for r in h3:
        print(r["dataset"], r["strategy"], "adwin:", {k: v for k, v in r["adwin"].items() if k != "diff_ci"},
              "\n            ph:", {k: v for k, v in r["ph"].items() if k != "diff_ci"})
    print("H3 per dataset:", verdict, "-> H3", "PASS" if h3_pass else "FAIL")
    print()
    print(TH.round(5).to_string(index=False))


if __name__ == "__main__":
    main()
