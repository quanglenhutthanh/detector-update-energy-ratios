"""Miss-detection (β) extension on the DEVELOPMENT seeds 0..4 (EXPLORATORY: the extension was designed after seeing these very
results in model_check.csv, so nothing here is confirmatory; the confirmatory check needs unseen seeds and a spec
locked in registration §7 beforehand).

Per cell, from results/model_check.csv (variant primary: gamma = 0, n_d = 0, 3-strategy energies):
  E[U] = E[K] + beta / (lam (1 - beta)),   beta = miss rate of the detector in the replay
  T_l  = exact same-accuracy period (gamma = 0): lam T_l = 1/q + W0(-exp(-1/q)/q), q = 1/(1 + lam E[U])
  rho_pred_beta = (E_d + E_u (lam + alpha)/(1 + lam E[U])) T_l / E_u
Also the beta = 0 prediction with the exact T_l (to separate the effect of beta from the effect of replacing the
Theorem-2 bracket midpoint by the exact root).
usage: python3 model_check_beta_dev.py -> results/model_check_beta_dev.csv
"""
import os

import numpy as np
import pandas as pd
from scipy.special import lambertw

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def T_exact(lam, EU):
    q = 1 / (1 + lam * EU)
    return float(np.real(1 / q + lambertw(-np.exp(-1 / q) / q, 0))) / lam


def main():
    R = pd.read_csv(os.path.join(RES, "model_check.csv"))
    R = R[R.variant == "primary"].copy()
    rows = []
    for _, r in R.iterrows():
        o = dict(dataset=r.dataset, strategy=r.strategy, detector=r.detector, beta=r.miss_rate, rho_emp=r.rho_emp,
                 T_l_emp=r.T_l_emp, upd_rate_emp=r.upd_rate_emp, rho_pred_registered=r.rho_pred, err_registered=r.rel_err)
        for tag, beta in (("beta0_exactT", 0.0), ("beta", r.miss_rate)):
            EU = r.EK + (beta / (r.lam * (1 - beta)) if beta < 1 else np.inf)
            Tl = T_exact(r.lam, EU)
            rate = (r.lam + r.alpha) / (1 + r.lam * EU)
            rho = (r.E_d_mJ + r.E_u_mJ * rate) * Tl / r.E_u_mJ
            o.update({f"EU_{tag}": EU, f"T_l_{tag}": Tl, f"upd_rate_{tag}": rate, f"rho_{tag}": rho,
                      f"err_{tag}": abs(rho - r.rho_emp) / r.rho_emp, f"same_side_{tag}": bool((rho < 1) == (r.rho_emp < 1))})
        rows.append(o)
    D = pd.DataFrame(rows)
    D.to_csv(os.path.join(RES, "model_check_beta_dev.csv"), index=False)
    pd.set_option("display.width", 250)
    print(D[["dataset", "strategy", "detector", "beta", "T_l_emp", "T_l_beta0_exactT", "T_l_beta", "upd_rate_emp",
             "upd_rate_beta", "rho_emp", "rho_pred_registered", "rho_beta0_exactT", "rho_beta", "err_registered",
             "err_beta0_exactT", "err_beta", "same_side_beta"]].round(4).to_string())
    for ds, g in D.groupby("dataset"):
        print(ds, "cells within 15 % and same side:", "registered", int((g.err_registered <= .15).sum()),
              "| beta=0 exact T", int(((g.err_beta0_exactT <= .15) & g.same_side_beta0_exactT).sum()),
              "| beta", int(((g.err_beta <= .15) & g.same_side_beta).sum()), "of", len(g),
              "| same side with beta:", int(g.same_side_beta.sum()))


if __name__ == "__main__":
    main()
