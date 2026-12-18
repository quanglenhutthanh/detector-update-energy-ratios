"""Break-even model — Monte Carlo validation of the break-even model.

H1 (registration): closed forms l_P(T), l_D, update rate vs event-driven simulation
              (>= 2000 replicates / cell, >= 12 cells; fail if rel.err > 2 % AND formula outside 95 % CI).
H2 (registration): Theorem 1 (exact break-even) predicts the sign of "triggered is efficient vs periodic frontier"
              in >= 95 % of kappa grid points outside a +-5 % band around the threshold.
              Also reported: closed-form leading-order threshold kappa*_0 = 1/theta - alpha - nu (Theorem 3).

Run: python3 02_theory/mc_check.py   (writes 02_theory/results/*.csv)
"""
import json
import os
import sys
import numpy as np
from scipy import integrate, optimize

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
os.makedirs(OUT, exist_ok=True)
RHO = 1.0


# ---------------------------------------------------------------- formulas (theorem.md)
def R(v, g):
    return RHO * np.power(np.maximum(v, 0.0), g + 1) / (g + 1)


def ellP(T, lam, g):
    """exact periodic loss rate (Lemma 1), numerical quadrature for general gamma"""
    val = integrate.quad(lambda t: lam * np.exp(-lam * t) * R(T - t, g), 0, T, epsabs=0, epsrel=1e-11, limit=200)[0]
    return val / T


class Kdist:
    """number of detector runs (>=1) after onset until alarm; delay D = (K-1+U)/f_d, U~U(0,1)"""

    def __init__(self, kind, par):
        self.kind, self.par = kind, par
        if kind == "fixed":
            self.support, self.pmf = np.array([par]), np.array([1.0])
        elif kind == "geom":  # mean par, support 1,2,...
            p = 1.0 / par
            k = np.arange(1, int(par * 40) + 1)
            self.support, self.pmf = k, p * (1 - p) ** (k - 1)
            self.pmf /= self.pmf.sum()
        else:
            raise ValueError

    def sample(self, rng, n):
        if self.kind == "fixed":
            return np.full(n, self.par)
        return rng.geometric(1.0 / self.par, n)

    def mom_D(self, m, fd):
        """E[D^m] exactly: E_K[(K^{m+1}-(K-1)^{m+1})/(m+1)] / f_d^m"""
        k = self.support.astype(float)
        return float(np.sum(self.pmf * (k ** (m + 1) - (k - 1) ** (m + 1)) / (m + 1))) / fd ** m

    def label(self):
        return f"{self.kind}{self.par}"


def ellD_formula(lam, fd, g, K):
    ED = K.mom_D(1, fd)
    EDg = K.mom_D(g + 1, fd)
    return lam * RHO * EDg / ((g + 1) * (1 + lam * ED))


def upd_rate_formula(lam, fd, alpha, K):
    ED = K.mom_D(1, fd)
    return (lam + alpha * fd) / (1 + lam * ED)


def theta(g, K, fd):
    """theta_g = ((g+2) E[Ktilde^{g+1}])^{1/(g+1)},  Ktilde = f_d D"""
    return ((g + 2) * K.mom_D(g + 1, fd) * fd ** (g + 1)) ** (1.0 / (g + 1))


def T_ell(ell_target, lam, g, Tmax=1e9):
    f = lambda T: ellP(T, lam, g) - ell_target
    lo, hi = 1e-9, 1.0
    while f(hi) < 0:
        hi *= 2
        if hi > Tmax:
            raise RuntimeError("no root")
    return optimize.brentq(f, lo, hi, xtol=1e-12, rtol=1e-12)


# ---------------------------------------------------------------- simulators
def sim_periodic(lam, T, g, rng, n_rep=2000, n_cycles=50):
    """event-driven: Poisson onsets on [0, n_cycles*T]; update at kT; degradation clock from
    first unremedied onset; returns per-replicate time-average loss."""
    H = n_cycles * T
    out = np.empty(n_rep)
    for r in range(n_rep):
        n = rng.poisson(lam * H)
        on = np.sort(rng.uniform(0, H, n))
        cyc = np.floor(on / T).astype(int)
        # first onset per cycle
        first_idx = np.unique(cyc, return_index=True)[1]
        first = on[first_idx]
        ends = (cyc[first_idx] + 1) * T
        out[r] = R(ends - first, g).sum() / H
    return out


def sim_triggered(lam, fd, g, alpha, K, rng, n_rep=2000, n_ep=50):
    """event-driven: detector runs on grid (j+phi)/f_d; onset s -> alarm at K-th run after s;
    update at alarm restores accuracy; onsets during an open episode are absorbed;
    idle-period runs raise false alarms w.p. alpha (each = one update, no accuracy effect).
    returns per-replicate (loss rate, update rate)."""
    H = n_ep / lam
    loss = np.empty(n_rep)
    upd = np.empty(n_rep)
    for r in range(n_rep):
        phi = rng.uniform()
        t, L, U = 0.0, 0.0, 0
        while True:
            s = t + rng.exponential(1 / lam)  # next onset after last update (memoryless)
            if s >= H:
                n_idle_runs = np.floor(H * fd - phi) - np.floor(t * fd - phi)
                U += rng.binomial(int(max(n_idle_runs, 0)), alpha) if alpha > 0 else 0
                break
            # idle runs strictly in (t, s)
            n_idle_runs = np.floor(s * fd - phi) - np.floor(t * fd - phi)
            if alpha > 0:
                U += rng.binomial(int(max(n_idle_runs, 0)), alpha)
            j0 = np.ceil(s * fd - phi)
            k = K.sample(rng, 1)[0]
            tdet = (j0 + k - 1 + phi) / fd
            if tdet >= H:
                L += R(H - s, g)
                break
            L += R(tdet - s, g)
            U += 1
            t = tdet
        loss[r] = L / H
        upd[r] = U / H
    return loss, upd


def ci95(x):
    m = x.mean()
    se = x.std(ddof=1) / np.sqrt(len(x))
    return m, m - 1.96 * se, m + 1.96 * se


# ---------------------------------------------------------------- H1
def run_H1(rng):
    rows = []
    # periodic cells
    for g in (0, 1, 2):
        for lT in (0.1, 0.5, 2.0):
            lam, T = 0.01, lT / 0.01
            sim = sim_periodic(lam, T, g, rng)
            m, lo, hi = ci95(sim)
            f = ellP(T, lam, g)
            rows.append(dict(cell=f"periodic g={g} lamT={lT}", formula=f, mc=m, ci_lo=lo, ci_hi=hi,
                             rel_err=(m - f) / f, in_ci=lo <= f <= hi))
    # triggered cells
    for g in (0, 1, 2):
        for K in (Kdist("fixed", 5), Kdist("geom", 20)):
            for lam in (0.002, 0.02):
                fd, alpha = 1.0, 0.001
                sl, su = sim_triggered(lam, fd, g, alpha, K, rng)
                m, lo, hi = ci95(sl)
                f = ellD_formula(lam, fd, g, K)
                rows.append(dict(cell=f"triggered-loss g={g} K={K.label()} lam={lam}", formula=f, mc=m,
                                 ci_lo=lo, ci_hi=hi, rel_err=(m - f) / f, in_ci=lo <= f <= hi))
                m, lo, hi = ci95(su)
                f = upd_rate_formula(lam, fd, alpha, K)
                rows.append(dict(cell=f"triggered-updrate g={g} K={K.label()} lam={lam}", formula=f, mc=m,
                                 ci_lo=lo, ci_hi=hi, rel_err=(m - f) / f, in_ci=lo <= f <= hi))
    return rows


# ---------------------------------------------------------------- H2
def mc_periodic_curve(lam, g, Tgrid, rng, n_cycles=2_000_000):
    """fast MC of l_P on a grid: per cycle N~Poisson(lam T) onsets, first onset = T*min(U_1..U_N)"""
    out = []
    for T in Tgrid:
        N = rng.poisson(lam * T, n_cycles)
        hit = N > 0
        umin = 1 - rng.uniform(size=hit.sum()) ** (1.0 / N[hit])  # min of N uniforms
        out.append(R(T * (1 - umin), g).sum() / (n_cycles * T))
    return np.array(out)


H2_CONFIGS = [
    dict(name="C1", g=0, K=("fixed", 10), alpha=0.001, nu=0.0005),
    dict(name="C2", g=1, K=("fixed", 10), alpha=0.001, nu=0.0005),
    dict(name="C3", g=0, K=("geom", 20), alpha=0.0005, nu=0.0002),
    dict(name="C4", g=1, K=("geom", 20), alpha=0.0, nu=0.001),
    dict(name="C5", g=2, K=("fixed", 5), alpha=0.002, nu=0.002),
    dict(name="C6-stress", g=0, K=("fixed", 30), alpha=0.0, nu=0.005),
]


def run_H2(rng):
    rows, summ = [], []
    Eu, fd = 1.0, 1.0
    for c in H2_CONFIGS:
        g, K, alpha, lam = c["g"], Kdist(*c["K"]), c["alpha"], c["nu"] * fd
        th = theta(g, K, fd)
        k0 = 1 / th - alpha - lam / fd  # Theorem 3 leading order
        # exact (Theorem 1)
        lD = ellD_formula(lam, fd, g, K)
        Tl = T_ell(lD, lam, g)
        rate = upd_rate_formula(lam, fd, alpha, K)
        k_exact = (Eu / Tl - Eu * rate) / (Eu * fd)  # P_D(kappa) = kappa fd Eu + rate Eu  vs Eu/T_l
        # sandwich (Theorem 2)
        ED = K.mom_D(1, fd)
        Tstar = ((g + 2) * K.mom_D(g + 1, fd) / (1 + lam * ED)) ** (1 / (g + 1))
        a = lam * Tstar / (g + 3)
        b = (1 - np.sqrt(1 - 4 * a)) / 2
        k_suff = (Eu * (1 - b) / Tstar - Eu * rate) / fd   # below -> triggered efficient
        k_rev = (Eu / Tstar - Eu * rate) / fd               # above -> periodic dominates
        # MC
        sl, su = sim_triggered(lam, fd, g, alpha, K, rng, n_rep=2000, n_ep=50)
        lD_mc, rate_mc = sl.mean(), su.mean()
        Tgrid = np.geomspace(Tl / 3, Tl * 3, 61)
        lp_mc = mc_periodic_curve(lam, g, Tgrid, rng)
        lp_mc = np.maximum.accumulate(lp_mc)  # enforce monotone (MC noise) for interpolation
        Tl_mc = float(np.interp(lD_mc, lp_mc, Tgrid))
        kgrid = np.linspace(0.5, 1.5, 101) * k_exact
        n_ok_ex = n_ok_0 = n_out = 0
        for kap in kgrid:
            PD_mc = kap * fd * Eu + rate_mc * Eu
            mc_sign = PD_mc < Eu / Tl_mc
            pred_ex = kap < k_exact
            pred_0 = kap < k0
            outside = abs(kap - k_exact) > 0.05 * k_exact
            if outside:
                n_out += 1
                n_ok_ex += pred_ex == mc_sign
                n_ok_0 += pred_0 == mc_sign
            rows.append(dict(config=c["name"], kappa=kap, mc_triggered_efficient=mc_sign,
                             pred_thm1=pred_ex, pred_thm3_leading=pred_0, outside_band=outside))
        summ.append(dict(config=c["name"], gamma=g, K=K.label(), alpha=alpha, nu=c["nu"], theta=th,
                         kappa_exact_thm1=k_exact, kappa_thm3_leading=k0, kappa_suff_thm2=k_suff,
                         kappa_rev_thm2=k_rev, kappa_mc=(Eu / Tl_mc - rate_mc * Eu) / fd,
                         T_ell=Tl, T_ell_mc=Tl_mc, T_star=Tstar,
                         acc_thm1=n_ok_ex / n_out, acc_thm3=n_ok_0 / n_out, n_outside=n_out))
    return rows, summ


def main():
    rng = np.random.default_rng(0x013528FF)
    import csv
    h1 = run_H1(rng)
    with open(os.path.join(OUT, "mc_H1.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(h1[0].keys()))
        w.writeheader(), w.writerows(h1)
    fail = [r for r in h1 if abs(r["rel_err"]) > 0.02 and not r["in_ci"]]
    print("== H1 ==")
    for r in h1:
        print(f"  {r['cell']:<48s} formula={r['formula']:.5g}  mc={r['mc']:.5g}  "
              f"rel={100*r['rel_err']:+.2f}%  inCI={r['in_ci']}")
    print(f"H1: {len(h1)} cells, {len(fail)} failing (|rel|>2% and outside CI) -> {'PASS' if not fail else 'FAIL'}")

    h2rows, h2s = run_H2(rng)
    with open(os.path.join(OUT, "mc_H2_grid.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(h2rows[0].keys()))
        w.writeheader(), w.writerows(h2rows)
    with open(os.path.join(OUT, "mc_H2_summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(h2s[0].keys()))
        w.writeheader(), w.writerows(h2s)
    print("== H2 ==")
    for s in h2s:
        print(f"  {s['config']:<10s} g={s['gamma']} K={s['K']:<8s} nu={s['nu']:<7} theta={s['theta']:.2f} "
              f"k*_thm1={s['kappa_exact_thm1']:.5f} k*_mc={s['kappa_mc']:.5f} k*_lead={s['kappa_thm3_leading']:.5f} "
              f"[suff {s['kappa_suff_thm2']:.5f}, rev {s['kappa_rev_thm2']:.5f}] "
              f"acc_thm1={100*s['acc_thm1']:.1f}% acc_lead={100*s['acc_thm3']:.1f}%")
    tot = sum(s["n_outside"] for s in h2s)
    a1 = sum(s["acc_thm1"] * s["n_outside"] for s in h2s) / tot
    a3 = sum(s["acc_thm3"] * s["n_outside"] for s in h2s) / tot
    print(f"H2 (Thm 1 exact): {100*a1:.1f}% sign agreement outside +-5% band -> {'PASS' if a1 >= 0.95 else 'FAIL'}")
    print(f"    (Thm 3 leading-order kappa*_0, secondary): {100*a3:.1f}%")
    json.dump(dict(H1_pass=not fail, H1_cells=len(h1), H2_acc_thm1=a1, H2_acc_thm3=a3),
              open(os.path.join(OUT, "mc_verdict.json"), "w"), indent=2)
    return 0 if (not fail and a1 >= 0.95) else 1


if __name__ == "__main__":
    sys.exit(main())
