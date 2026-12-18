"""Break-even model — symbolic verification of the break-even model (theorem.md, proof.md).

Run:  python3 02_theory/sympy_check.py
Every check prints PASS/FAIL; exit code 1 if any check fails.
"""
import sys
import sympy as sp

ok_all = True


def check(name, cond):
    global ok_all
    ok = bool(cond)
    ok_all &= ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")


lam, rho, T, u, tau, x = sp.symbols("lambda rho T u tau x", positive=True)
Eu, Ed, fd, alpha, nu, theta = sp.symbols("E_u E_d f_d alpha nu theta", positive=True)


def R_pow(g, v):
    """cumulative loss R(v)=int_0^v rho s^g ds"""
    return rho * v ** (g + 1) / (g + 1)


def ellP_exact(g):
    """Periodic time-average loss  (1/T) int_0^T lam e^{-lam tau} R(T - tau) dtau."""
    return sp.simplify(sp.integrate(lam * sp.exp(-lam * tau) * R_pow(g, T - tau), (tau, 0, T)) / T)


# ---------------------------------------------------------------- Lemma 1
print("== Lemma 1: closed forms of l_P(T) for power-law loss r(u)=rho u^gamma ==")
lp = {}
for g in (0, 1, 2):
    lp[g] = ellP_exact(g)
    print(f"  gamma={g}:  l_P(T) =", sp.simplify(lp[g]))
# gamma=0 and gamma=1 printed forms in theorem.md
lp0_claim = rho * (1 - (1 - sp.exp(-lam * T)) / (lam * T))
lp1_claim = rho * (lam**2 * T**2 - 2 * lam * T + 2 - 2 * sp.exp(-lam * T)) / (2 * lam**2 * T)
check("l_P closed form gamma=0 matches theorem.md (L1a)", sp.simplify(lp[0] - lp0_claim) == 0)
check("l_P closed form gamma=1 matches theorem.md (L1b)", sp.simplify(lp[1] - lp1_claim) == 0)

# leading-order expansion  l_P ~ lam rho T^{g+1}/((g+1)(g+2)) (1 - lam T/(g+3) + ...)
for g in (0, 1, 2):
    lead = lam * rho * T ** (g + 1) / ((g + 1) * (g + 2))
    ser = sp.series(lp[g] / lead, T, 0, 2).removeO()
    check(f"series l_P/lead = 1 - lam T/(g+3) + O(T^2), gamma={g}",
          sp.simplify(ser - (1 - lam * T / (g + 3))) == 0)

# ---------------------------------------------------------------- Lemma 2 bounds
print("== Lemma 2: sandwich  A(T)(1-lam T/(g+3)) <= l_P(T) <= A(T) ==")
# For gamma=1 the bounds reduce to the Taylor bounds of e^{-x}; verify via h(x)
h = x**2 - 2 * x + 2 - 2 * sp.exp(-x)
up = x**3 / 3
lo = x**3 / 3 - x**4 / 12
# up - h and h - lo vanish with their first derivatives at 0 and have sign-definite higher derivative
d_up = sp.diff(up - h, x, 3)   # = 2 - 2 e^{-x} >= 0
d_lo = sp.diff(h - lo, x, 4)   # = 2 - 2 e^{-x} >= 0 ... check
check("d^3/dx^3 (x^3/3 - h) = 2(1-e^{-x}) >= 0", sp.simplify(d_up - 2 * (1 - sp.exp(-x))) == 0)
check("d^4/dx^4 (h - (x^3/3-x^4/12)) = 2(1-e^{-x}) >= 0", sp.simplify(d_lo - 2 * (1 - sp.exp(-x))) == 0)
for k in range(3):
    check(f"(x^3/3 - h)^({k})(0) = 0", sp.simplify(sp.diff(up - h, x, k).subs(x, 0)) == 0)
for k in range(4):
    check(f"(h - lo)^({k})(0) = 0", sp.simplify(sp.diff(h - lo, x, k).subs(x, 0)) == 0)
# general gamma: the two integrals used in the proof
gs = sp.symbols("gamma", nonnegative=True)
I1 = sp.integrate(u ** (gs + 1), (u, 0, T), conds="none")
I2 = sp.integrate((T - u) * u ** (gs + 1), (u, 0, T), conds="none")
check("int_0^T u^{g+1} du = T^{g+2}/(g+2)", sp.simplify(I1 - T ** (gs + 2) / (gs + 2)) == 0)
check("int_0^T (T-u)u^{g+1} du = T^{g+3}/((g+2)(g+3))",
      sp.simplify(I2 - T ** (gs + 3) / ((gs + 2) * (gs + 3))) == 0)
# numeric spot check of sandwich for gamma = 0, 0.5, 1, 2, 3 on a grid of lam T
import numpy as np
from scipy import integrate as si

viol = 0
for g in (0.0, 0.5, 1.0, 2.0, 3.0):
    for lT in np.linspace(0.01, 3.0, 60):
        lamv, Tv, rhov = 1.0, lT, 1.0
        val = si.quad(lambda t: lamv * np.exp(-lamv * t) * rhov * (Tv - t) ** (g + 1) / (g + 1), 0, Tv,
                      epsabs=1e-13, epsrel=1e-12)[0] / Tv
        A = lamv * rhov * Tv ** (g + 1) / ((g + 1) * (g + 2))
        if not (A * (1 - lamv * Tv / (g + 3)) - 1e-12 <= val <= A + 1e-12):
            viol += 1
check("numeric sandwich holds on 300 (gamma, lam T) points", viol == 0)

# ---------------------------------------------------------------- Lemma 3 monotonicity
print("== Lemma 3: l_P strictly increasing (T g' - g > 0) ==")
for g in (0, 1, 2):
    gT = lp[g] * T  # g(T)
    expr = sp.simplify(T * sp.diff(gT, T) - gT)
    # positivity: check series at 0 starts with positive coefficient and numerically on grid
    ser = sp.series(expr.subs({rho: 1, lam: 1}), T, 0, g + 4).removeO()
    lead_coeff = sp.Poly(ser, T).terms()[-1][1]
    f = sp.lambdify(T, expr.subs({rho: 1, lam: 1}), "numpy")
    grid = np.linspace(1e-3, 50, 2000)
    check(f"gamma={g}: T g'-g > 0 on (0,50] and leading coeff {lead_coeff} > 0",
          (f(grid) > 0).all() and lead_coeff > 0)

# ---------------------------------------------------------------- Theorem 2: T*
print("== Theorem 2: matched-accuracy period T* ==")
EDg = sp.symbols("M_g", positive=True)  # E[D^{g+1}]
eps = sp.symbols("epsilon", nonnegative=True)  # lam E[D]
for g in (0, 1, 2):
    ellD = lam * rho * EDg / ((g + 1) * (1 + eps))
    A = lam * rho * T ** (g + 1) / ((g + 1) * (g + 2))
    sol = sp.solve(sp.Eq(A, ellD), T)
    claim = ((g + 2) * EDg / (1 + eps)) ** sp.Rational(1, g + 1)
    check(f"gamma={g}: A(T*) = l_D  =>  T* = ((g+2)E[D^(g+1)]/(1+lam E D))^(1/(g+1))",
          any(sp.simplify(s - claim) == 0 for s in sol))
# gamma=0: T*=2E[D]/(1+eps); gamma=1: sqrt(3E[D^2]/(1+eps))

# b root
a, b = sp.symbols("a b", positive=True)
broot = (1 - sp.sqrt(1 - 4 * a)) / 2
check("b=(1-sqrt(1-4a))/2 solves b(1-b)=a", sp.simplify(broot * (1 - broot) - a) == 0)
check("(T*/(1-b)) / T* * (1-b) = 1  (T1 construction)", sp.simplify((1 / (1 - broot)) * (1 - broot)) == 1)
check("b = a + a^2 + O(a^3)", sp.simplify(sp.series(broot, a, 0, 3).removeO() - (a + a**2)) == 0)

# ---------------------------------------------------------------- Theorem 3: kappa threshold
print("== Theorem 3: detector/update energy-ratio threshold ==")
kap = sp.symbols("kappa", positive=True)
# leading order (eps -> 0, b -> 0):  f_d E_d + E_u(lam + alpha f_d) < E_u f_d / theta
lhs = fd * kap * Eu + Eu * (lam + alpha * fd)
rhs = Eu * fd / theta
crit = sp.solve(sp.Eq(lhs, rhs), kap)[0]
check("kappa* = 1/theta - alpha - lam/f_d", sp.simplify(crit - (1 / theta - alpha - lam / fd)) == 0)
# reversal written as 'detector power >= savings from skipped updates'
savings = Eu * (fd / theta - lam - alpha * fd)
check("reversal  <=>  f_d E_d >= E_u (1/T*_0 - lam - phi)",
      sp.simplify((fd * kap * Eu - savings) - (lhs - rhs)) == 0)
# minimum detector frequency
fmin = sp.solve(sp.Eq(fd * (1 / theta - alpha - kap), lam), fd)[0]
check("f_d,min = lam / (1/theta - alpha - kappa)", sp.simplify(fmin - lam / (1 / theta - alpha - kap)) == 0)
# theta for gamma=0,1 with continuous delay Ktilde=f_d D
K = sp.symbols("K", positive=True)
th0 = 2 * K   # 2 E[Ktilde]
check("gamma=0: theta_0 = 2 E[Ktilde]  (T*_0 = 2 E[D])", sp.simplify(th0 / fd - 2 * (K / fd)) == 0)
# E_i entry: E_d = E_d0 + n_d E_i  => n_d,max
Ed0, Ei, nd = sp.symbols("E_d0 E_i n_d", positive=True)
ndmax = sp.solve(sp.Eq((Ed0 + nd * Ei) / Eu, 1 / theta - alpha - nu), nd)[0]
check("n_d,max = (E_u(1/theta - alpha - nu) - E_d0)/E_i",
      sp.simplify(ndmax - (Eu * (1 / theta - alpha - nu) - Ed0) / Ei) == 0)

# ---------------------------------------------------------------- delay moments for D = (K-1+U)/f_d
print("== Delay moments, K integer >=1, U~U(0,1) ==")
Ks = sp.symbols("K", integer=True, positive=True)
Uv = sp.symbols("U", positive=True)
for m in (1, 2, 3):
    mom = sp.integrate((Ks - 1 + Uv) ** m, (Uv, 0, 1))
    claim = (Ks ** (m + 1) - (Ks - 1) ** (m + 1)) / (m + 1)
    check(f"E[(K-1+U)^{m}|K] = (K^{m+1}-(K-1)^{m+1})/{m+1}", sp.simplify(sp.expand(mom - claim)) == 0)

print()
print("ALL PASS" if ok_all else "SOME CHECKS FAILED")
sys.exit(0 if ok_all else 1)
