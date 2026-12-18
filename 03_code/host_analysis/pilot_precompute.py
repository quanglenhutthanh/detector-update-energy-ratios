"""Pilot design — CI of Δacc before/after the host extension and the η separation zone in r.

η_s = mean(E_u,s) / mean(Δacc_s). Energy is unknown before measurement, so it is normalised (mean 1 per
strategy) and r = E_u(TinyOL)/E_u(head-only) is scanned analytically: with bootstrap draws
A_s = mean(E*)/mean(Δacc*) (energy mean 1), CI(η_TinyOL) = r · CI(A_t), CI(η_head) = CI(A_h), hence
  CIs separate  <=>  r > P97.5(A_h)/P2.5(A_t)   (r_hi, TinyOL costs more per point)
                 or  r < P2.5(A_h)/P97.5(A_t)   (r_lo, TinyOL cheaper per point)   [P = percentile].
Energy noise: per-run E = 1 + CV·N(0,1), 5 seeds × 10 reps (device design), CV ∈ {0, 5 %}.
(i)  original definition: Δacc of the 5 device seeds × 10 reps (pilot_dryrun_expected_acc.csv), paired rows,
     two-level bootstrap seed -> rep (as merge_logs.py).
(ii) combined definition: energy 5 seeds × 10 reps (device) and Δacc 20 seeds × 10 windows (dacc_extended.csv),
     bootstrapped independently, each two-level.
B = 10 000. Writes results/pilot_precompute.json and prints a table.
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
B = 10000
FAIL_ACC = 0.8


def boot_means(groups, rng, B):
    """two-level bootstrap of the grand mean: groups = list of 1-D arrays (one per seed)"""
    k = len(groups)
    out = np.empty(B)
    for b in range(B):
        ss = rng.integers(0, k, k)
        tot = n = 0
        for s in ss:
            g = groups[s]
            tot += g[rng.integers(0, len(g), len(g))].sum()
            n += len(g)
        out[b] = tot / n
    return out


def boot_paired_ratio(E, D, rng, B):
    """two-level bootstrap of mean(E)/mean(D) with paired rows; E, D = lists of arrays per seed"""
    k = len(E)
    out = np.empty(B)
    for b in range(B):
        ss = rng.integers(0, k, k)
        se = sd = 0.0
        for s in ss:
            i = rng.integers(0, len(E[s]), len(E[s]))
            se += E[s][i].sum()
            sd += D[s][i].sum()
        out[b] = se / sd
    return out


def zone(Ah, At):
    lo_h, hi_h = np.percentile(Ah, [2.5, 97.5])
    lo_t, hi_t = np.percentile(At, [2.5, 97.5])
    r_lo = lo_h / hi_t if hi_t > 0 else float("nan")
    r_hi = hi_h / lo_t if lo_t > 0 else float("inf")
    return float(r_lo), float(r_hi)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=["gas", "cwru"], default="gas")
    ds = ap.parse_args().dataset
    rng = np.random.default_rng(0x013528FF)
    ext = pd.read_csv(os.path.join(RES, "dacc_extended.csv" if ds == "gas" else "dacc_extended_cwru.csv"))
    if ds == "gas":
        dry = pd.read_csv(os.path.join(RES, "pilot_dryrun_expected_acc.csv"))
    else:
        # no device dry-run for CWRU: the "before"/original rows are a PROXY = seeds 0..4 x 10 windows
        dry = pd.concat([pd.DataFrame(dict(strategy=st, seed=ext.seed, rep=ext.window,
                                           delta_pts=100 * (ext[f"acc_post_{st}"] - ext.acc_pre)))
                         for st in ("head_only", "tinyol")])
        dry = dry[dry.seed < 5]
    ext["d_head_only"] = 100 * (ext.acc_post_head_only - ext.acc_pre)
    ext["d_tinyol"] = 100 * (ext.acc_post_tinyol - ext.acc_pre)
    src = ext.groupby("seed")[["src_train_acc", "src_val_acc"]].first()
    failed = sorted(int(s) for s in src.index[src.src_train_acc < FAIL_ACC])
    res = dict(B=B, failed_seeds=failed, src_acc=src.round(4).to_dict(orient="index"), dacc={}, zones={})

    def dacc_ci(groups):
        m = boot_means(groups, rng, B)
        return float(np.mean(np.concatenate(groups))), [float(x) for x in np.percentile(m, [2.5, 97.5])], m

    D_before, D_after, D_after_ok = {}, {}, {}
    for st in ("head_only", "tinyol"):
        gb = [g.delta_pts.values for _, g in dry[dry.strategy == st].groupby("seed")]
        ga = [g[f"d_{st}"].values for _, g in ext.groupby("seed")]
        gk = [g[f"d_{st}"].values for s, g in ext.groupby("seed") if s not in failed]
        D_before[st], D_after[st], D_after_ok[st] = gb, ga, gk
        for name, gr in (("before_5seed_x10rep", gb), ("after_20seed_x10win", ga), ("after_excl_failed", gk)):
            mean, ci, _ = dacc_ci(gr)
            res["dacc"].setdefault(st, {})[name] = dict(mean=mean, ci=ci, ci_width=ci[1] - ci[0],
                                                        n_seeds=len(gr))

    for cv in (0.0, 0.05):
        E = {st: [1 + cv * rng.standard_normal(10) for _ in range(5)] for st in ("head_only", "tinyol")}
        # (i) original: paired with the 5 device seeds
        A = {st: boot_paired_ratio(E[st], D_before[st], rng, B) for st in E}
        res["zones"][f"original_cv{int(cv*100)}"] = zone(A["head_only"], A["tinyol"])
        # (ii) combined definition: independent bootstrap of energy (device) and Δacc (host extended)
        for tag, DD in (("combined", D_after), ("combined_excl_failed", D_after_ok)):
            A = {st: boot_means(E[st], rng, B) / boot_means(DD[st], rng, B) for st in E}
            res["zones"][f"{tag}_cv{int(cv*100)}"] = zone(A["head_only"], A["tinyol"])

    with open(os.path.join(RES, "pilot_precompute.json" if ds == "gas" else "pilot_precompute_cwru.json"), "w") as f:
        json.dump(res, f, indent=2)
    print("failed seeds (src acc < 0.8):", failed)
    for st, v in res["dacc"].items():
        for k, x in v.items():
            print(f"{st:10s} {k:22s} mean {x['mean']:6.2f}  CI [{x['ci'][0]:6.2f}; {x['ci'][1]:6.2f}]  width {x['ci_width']:.2f}")
    for k, (lo, hi) in res["zones"].items():
        print(f"zone {k:28s}: separated if r < {lo:.4f} or r > {hi:.4f}")


if __name__ == "__main__":
    main()
