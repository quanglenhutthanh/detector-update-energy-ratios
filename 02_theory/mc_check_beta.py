"""Miss-detection (β) extension — Monte Carlo check of the miss-detection extension (theorem_beta.md), event-level simulation.

Model: drift onsets = Poisson(lam). Each onset is detected with probability 1-beta (independently), after an
i.i.d. delay D; a missed onset is never detected by itself: the loss clock keeps running until a LATER onset is
detected (A2: later onsets are absorbed into the same loss clock). An update restores the baseline (A3).
Claim (Proposition 4): everything in Theorems 1 to 3 holds with D replaced by the effective delay
    U = D + B X,  B ~ Bernoulli(beta),  X ~ Exp(lam (1-beta))  (independent),
    E[U] = E[D] + beta / (lam (1-beta)),   E[U^2] = E[D^2] + 2 E[D] beta/(lam') + 2 beta/lam'^2,  lam' = lam (1-beta)
    l_D = lam E[R(U)] / (1 + lam E[U]),  update rate = lam / (1 + lam E[U])   (alpha = 0 here).
The simulation does NOT use U: it walks through the onsets one by one. As in A2/A4 of the base model, once an onset
is detected its alarm is the pending one and onsets arriving during its delay are absorbed (letting a later onset alarm
earlier would depart from the base model already at beta = 0).
T_l is computed EXACTLY from Lemma 1 (gamma = 0: lam T_l = 1/q + W0(-exp(-1/q)/q), q = 1/(1 + lam E[U])), because the
Theorem 2 bracket needs a = lam T*/(gamma+3) <= 0.25, which fails for most beta > 0 configurations.
Criteria (same spirit as H1): |relative error| <= 2 % on l_D and on the update rate in every configuration.
usage: python3 mc_check_beta.py  -> results/mc_check_beta.json
"""
import json
import os

import numpy as np
from scipy.optimize import brentq
from scipy.special import lambertw

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def simulate(lam, beta, ED, gamma, n_onsets, rng, shape=2.0):
    t = np.cumsum(rng.exponential(1 / lam, n_onsets))
    det = rng.random(n_onsets) >= beta
    D = rng.gamma(shape, ED / shape, n_onsets)
    alarm = np.where(det, t + D, np.inf)
    loss = 0.0
    n_upd = 0
    i = 0
    t_end = t[-1]
    while i < n_onsets:
        sigma = t[i]                      # first unaddressed onset
        j = i                             # first DETECTED onset at or after sigma triggers the (only) pending alarm;
        while j < n_onsets and not det[j]:    # onsets in between are missed, onsets during its delay are absorbed (A2)
            j += 1
        best = alarm[j] if j < n_onsets else np.inf
        if not np.isfinite(best) or best > t_end:
            t_end = sigma                 # truncate the horizon at the last complete cycle
            break
        u = best - sigma
        loss += u ** (gamma + 1) / (gamma + 1)
        n_upd += 1
        i = int(np.searchsorted(t, best, side="right"))  # onsets before the update are absorbed
    return loss / t_end, n_upd / t_end


def theory(lam, beta, ED, gamma, shape=2.0):
    lp = lam * (1 - beta)
    ED2 = ED ** 2 * (shape + 1) / shape
    EU = ED + beta / lp
    EU2 = ED2 + 2 * ED * beta / lp + 2 * beta / lp ** 2
    ER = EU if gamma == 0 else EU2 / 2
    lD = lam * ER / (1 + lam * EU)
    Tst = ((gamma + 2) * (EU if gamma == 0 else EU2) / (1 + lam * EU)) ** (1 / (gamma + 1))
    return dict(EU=EU, lD=lD, rate=lam / (1 + lam * EU), T_star=Tst)


def lP(T, lam, gamma):
    x = lam * T
    if gamma == 0:
        return 1 - (1 - np.exp(-x)) / x
    return (x * x - 2 * x + 2 - 2 * np.exp(-x)) / (2 * lam * lam * T)


def main():
    rng = np.random.default_rng(0x01352952)
    rows = []
    ok = True
    for lam in (0.0007, 0.002):
        for beta in (0.0, 0.2, 0.4, 0.67):
            for ED in (150.0, 480.0):
                for gamma in (0, 1):
                    th = theory(lam, beta, ED, gamma)
                    l, r = simulate(lam, beta, ED, gamma, 400000, rng)
                    Tl = brentq(lambda T: lP(T, lam, gamma) - th["lD"], 1e-6, 1e9) if th["lD"] < (1 if gamma == 0 else np.inf) else np.nan
                    if gamma == 0:  # closed form via Lambert W must equal the numerical root
                        q = 1 / (1 + lam * th["EU"])
                        Tw = float(np.real(1 / q + lambertw(-np.exp(-1 / q) / q, 0))) / lam
                        assert abs(Tw / Tl - 1) < 1e-6, (Tw, Tl)
                    a = lam * th["T_star"] / (gamma + 3)
                    hi = th["T_star"] / (1 - (1 - np.sqrt(1 - 4 * a)) / 2) if a <= 0.25 else np.nan
                    row = dict(lam=lam, beta=beta, ED=ED, gamma=gamma, EU=th["EU"], lD_theory=th["lD"], lD_mc=l,
                               err_lD=l / th["lD"] - 1, rate_theory=th["rate"], rate_mc=r, err_rate=r / th["rate"] - 1,
                               T_star=th["T_star"], T_l_exact=Tl, a=a, T_l_upper=hi,
                               bracket_ok=bool(np.isnan(hi) or (th["T_star"] <= Tl * (1 + 1e-9) and Tl <= hi * (1 + 1e-9))))
                    ok &= abs(row["err_lD"]) <= 0.02 and abs(row["err_rate"]) <= 0.02 and row["bracket_ok"]
                    rows.append(row)
    import pandas as pd
    R = pd.DataFrame(rows)
    pd.set_option("display.width", 220)
    print(R.round(4).to_string())
    print("max |err l_D| %.4f  max |err rate| %.4f  cells with a > 0.25 (Theorem 2 bracket undefined): %d/%d" % (
        R.err_lD.abs().max(), R.err_rate.abs().max(), int((R.a > 0.25).sum()), len(R)))
    print("MC beta extension", "PASS" if ok else "FAIL")
    os.makedirs(OUT, exist_ok=True)
    json.dump(dict(passed=bool(ok), rows=rows), open(os.path.join(OUT, "mc_check_beta.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
