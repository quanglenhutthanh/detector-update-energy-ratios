"""Quantitative check of the break-even model (registration §4; operational definition locked in registration §7).

Per cell (dataset x strategy x detector), per labelled sample (f_d = 1):
  rho = triggered energy / same-accuracy periodic energy (above the inference baseline); efficient <=> rho < 1.
  predicted : P_D = E_d + E_u (lam + alpha) / (1 + lam E[K]);  T* = ((g+2) E[K^(g+1)] / (1 + lam E[K]))^(1/(g+1)),
              a = lam T*/(g+3), b = (1 - sqrt(1 - 4a))/2, T_l in [T*, T*/(1-b)], point = geometric mean;
              rho_pred = P_D T_l / E_u.   a > 0.25 -> outside Theorem 2 -> not evaluable.
  empirical : E_trig = E_d + E_u n_updates/n;  periodic frontier = Pareto set of {none, periodic T} (seed means),
              linear interpolation of the update rate at the triggered accuracy; rho_emp = E_trig / (E_u rate).
              triggered accuracy outside the frontier range -> not evaluable.
  cell passes: same side of 1 AND |rho_pred - rho_emp| / rho_emp <= 0.15.  dataset passes: at least two thirds of evaluable cells.
Primary: gamma = 0, n_d = 0, energies of the 3-strategy sessions. Also: gamma = 1, n_d = 1, pilot energies.
usage: python3 model_check.py   -> results/model_check.csv, results/model_check.json
"""
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
MEAS = os.path.join(HERE, "..", "..", "05_measurements", "esp32s3_sessions")
PERIODS = [2000, 1000, 500, 200]
B = 10000
TOL = 0.15


def energies(folder):
    r = json.load(open(os.path.join(MEAS, folder, "summary.json")))
    return dict(E_u={s: v["E_u_net_mJ_mean"] for s, v in r["strategies"].items()},
                ph=r["E_detect_unit_net_mJ"]["mean"], adwin=r["E_adwin_unit_net_mJ"]["mean"],
                E_i=r["E_infer_unit_net_mJ"]["mean"])


def prep(x, det):
    """per-seed statistics of one (dataset, strategy): fast bootstrap without re-slicing the data frame"""
    seeds = sorted(x.seed.unique())
    P = dict(n=float(x.n_stream.iloc[0]), seeds=seeds, got=[], n_delay=[], extra=[], upd=[], acc=[],
             pol={k: ([], []) for k in ["none"] + [f"periodic{T}" for T in PERIODS]})
    for s in seeds:
        t = x[(x.seed == s) & (x.policy == det)].iloc[0]
        dl = json.loads(t.delays)
        P["got"].append(np.array([v for v in dl if v is not None], float) + 0.5)
        P["n_delay"].append(len(dl)); P["extra"].append(t.extra_alarms); P["upd"].append(t.n_updates); P["acc"].append(t.mean_acc)
        for k in P["pol"]:
            q = x[(x.seed == s) & (x.policy == k)].iloc[0]
            P["pol"][k][0].append(q.n_updates); P["pol"][k][1].append(q.mean_acc)
    for k in ("n_delay", "extra", "upd", "acc"):
        P[k] = np.array(P[k], float)
    P["pol"] = {k: (np.array(v[0], float), np.array(v[1], float)) for k, v in P["pol"].items()}
    return P


def cell(P, idx, Eu, Ed, gamma):
    """idx = indices of the seeds used (with repetition in the bootstrap)"""
    n = P["n"]
    got = np.concatenate([P["got"][i] for i in idx])
    out = dict(miss_rate=1 - len(got) / P["n_delay"][idx].sum(), status="ok")
    if len(got) == 0:
        return dict(out, status="no_detection")
    lam = P["n_delay"][idx[0]] / n
    alpha = P["extra"][idx].sum() / (len(idx) * n)
    EK, EKg = got.mean(), np.mean(got ** (gamma + 1))
    Tst = ((gamma + 2) * EKg / (1 + lam * EK)) ** (1 / (gamma + 1))
    a = lam * Tst / (gamma + 3)
    rate_pred = (lam + alpha) / (1 + lam * EK)
    out.update(lam=lam, alpha=alpha, EK=EK, T_star=Tst, a=a, upd_rate_pred=rate_pred,
               upd_rate_emp=P["upd"][idx].mean() / n, acc_trig=P["acc"][idx].mean())
    E_trig = Ed + Eu * out["upd_rate_emp"]
    # empirical periodic frontier (seed means), Pareto: accuracy strictly increasing with the update rate
    pts = [(0.0, P["pol"]["none"][1][idx].mean())]
    for T in PERIODS:
        u, ac = P["pol"][f"periodic{T}"]
        pts.append((u[idx].mean() / n, ac[idx].mean()))
    fr = [pts[0]]
    for r, acc in pts[1:]:
        if acc > fr[-1][1]:
            fr.append((r, acc))
    accs, rates = [f[1] for f in fr], [f[0] for f in fr]
    out.update(frontier_acc_lo=accs[0], frontier_acc_hi=accs[-1], frontier_pts=len(fr))
    if a > 0.25:
        out["status"] = "outside_theorem2"
    else:
        b = (1 - np.sqrt(1 - 4 * a)) / 2
        Tl_lo, Tl_hi = Tst, Tst / (1 - b)
        P_D = Ed + Eu * rate_pred
        out.update(T_l_lo=Tl_lo, T_l_hi=Tl_hi, T_l_pred=np.sqrt(Tl_lo * Tl_hi), rho_pred_lo=P_D * Tl_lo / Eu,
                   rho_pred_hi=P_D * Tl_hi / Eu, rho_pred=P_D * np.sqrt(Tl_lo * Tl_hi) / Eu)
    if out["acc_trig"] < accs[0]:
        out["status"] = "trig_below_frontier_range" if out["status"] == "ok" else out["status"] + "+below_range"
    elif out["acc_trig"] > accs[-1]:
        out["status"] = "trig_above_frontier_range" if out["status"] == "ok" else out["status"] + "+above_range"
    else:
        rp = float(np.interp(out["acc_trig"], accs, rates))
        out.update(periodic_rate_same_acc=rp, T_l_emp=(1 / rp if rp > 0 else np.inf),
                   rho_emp=(E_trig / (Eu * rp) if rp > 0 else np.inf))
    if out["status"] == "ok":
        out["rel_err"] = abs(out["rho_pred"] - out["rho_emp"]) / out["rho_emp"]
        out["same_side"] = bool((out["rho_pred"] < 1) == (out["rho_emp"] < 1))
        out["pass"] = bool(out["same_side"] and out["rel_err"] <= TOL)
    return out


def main():
    d = pd.read_csv(os.path.join(RES, "replay_summary.csv"))
    rng = np.random.default_rng(0x01352952)
    rows = []
    variants = [("primary", "3", 0, 0), ("gamma1", "3", 1, 0), ("nd1", "3", 0, 1), ("pilot_energy", "", 0, 0)]
    for tag, suf, gamma, nd in variants:
        for ds in ("gas", "cwru"):
            E = energies(ds + suf)
            for st in ("head_only", "tinyol", "replay"):
                if st not in E["E_u"]:
                    continue
                x = d[(d.dataset == ds) & (d.strategy == st)]
                for det in ("ph", "adwin"):
                    Ed = E[det] + nd * E["E_i"]
                    P = prep(x, det)
                    seeds = P["seeds"]
                    o = cell(P, np.arange(len(seeds)), E["E_u"][st], Ed, gamma)
                    o.update(variant=tag, dataset=ds, strategy=st, detector=det, gamma=gamma, n_d=nd,
                             E_u_mJ=E["E_u"][st], E_d_mJ=Ed, kappa=Ed / E["E_u"][st], n_seeds=len(seeds))
                    if tag == "primary":  # bootstrap over seeds
                        bs = {k: [] for k in ("rho_pred", "rho_emp", "rel_err")}
                        n_ok = 0
                        for _ in range(B):
                            ob = cell(P, rng.integers(0, len(seeds), len(seeds)), E["E_u"][st], Ed, gamma)
                            if ob["status"] == "ok":
                                n_ok += 1
                                for k in bs:
                                    bs[k].append(ob[k])
                            elif "rho_pred" in ob:
                                bs["rho_pred"].append(ob["rho_pred"])
                        o["boot_frac_evaluable"] = n_ok / B
                        for k in bs:
                            if len(bs[k]) > B // 20:
                                o[k + "_ci_lo"], o[k + "_ci_hi"] = np.percentile(bs[k], [2.5, 97.5])
                    rows.append(o)
    R = pd.DataFrame(rows)
    R.to_csv(os.path.join(RES, "model_check.csv"), index=False)
    verdict = {}
    for (tag, ds), g in R.groupby(["variant", "dataset"]):
        ev = g[g.status == "ok"]
        verdict[f"{tag}/{ds}"] = dict(cells=len(g), evaluable=len(ev), passed=int(ev["pass"].sum()) if len(ev) else 0,
                                      dataset_pass=bool(len(ev) >= 1 and ev["pass"].sum() >= 2 * len(ev) / 3),
                                      status_counts=g.status.value_counts().to_dict())
    json.dump(dict(tolerance=TOL, B=B, verdict=verdict), open(os.path.join(RES, "model_check.json"), "w"), indent=1)
    pd.set_option("display.width", 250)
    P = R[R.variant == "primary"]
    print(P[["dataset", "strategy", "detector", "status", "miss_rate", "a", "upd_rate_pred", "upd_rate_emp", "acc_trig",
             "frontier_acc_lo", "frontier_acc_hi", "T_l_pred", "T_l_emp", "rho_pred", "rho_emp", "rel_err", "pass"]].round(4).to_string())
    print(json.dumps(verdict, indent=1))


if __name__ == "__main__":
    main()
