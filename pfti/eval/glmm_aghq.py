"""Maximum-likelihood mixed-effects logistic regression for the Who&When study.

statsmodels has no maximum-likelihood GLMM (only variational Bayes), so this
module fits one directly by Gauss-Hermite quadrature over the nested random
effects:

    log  >  case  >  unit (model x case)  >  samples

    logit P(repeat) = X beta
                      + s_log  * z_log                      (per log)
                      + s_case * z_case                     (per case)
                      + s_slope * z_slope * inject          (per case: the
                                                             warning's effect
                                                             varies by case)
                      + s_unit * z_unit                     (per model x case)

with every z ~ N(0, 1) and independent. Any component can be switched off.
Within a unit all samples in one arm share the same linear predictor, so the
data reduce to (k_off of n_off, k_inject of n_inject) per unit and the
quadrature is cheap.

Inference on the inject coefficient: likelihood-ratio test (refit with it
fixed at 0) and a profile-likelihood 95% interval. Both avoid the Wald
approximation, which is poor with ~20 clusters.
"""
from __future__ import annotations

import numpy as np
from numpy.polynomial.hermite_e import hermegauss
from scipy.optimize import minimize, brentq
from scipy.special import expit, log_expit, logsumexp
from scipy.stats import chi2

COMPONENTS = ("log", "case", "slope", "unit", "corr")
MAX_PROFILE_FITS = 60   # refits allowed when searching the 95% interval   # corr: slope correlated with the case intercept


def _nodes(q):
    if q == 1:
        return np.zeros(1), np.zeros(1)          # log-weight 0 = weight 1
    x, w = hermegauss(q)
    return x, np.log(w / w.sum())


class NestedGLMM:
    """units: list of dicts with keys log, case, x (fixed-effect row without
    the inject column), k0, n0 (off), k1, n1 (inject)."""

    def __init__(self, units, x_names, components=("log", "case"), q=20):
        self.x_names = ["inject"] + list(x_names)
        self.comp = tuple(c for c in COMPONENTS if c in components)
        self.q = q
        X = np.array([u["x"] for u in units], float)
        self.X0 = np.column_stack([np.zeros(len(units)), X])   # off row
        self.X1 = np.column_stack([np.ones(len(units)), X])    # inject row
        self.k0 = np.array([u["k0"] for u in units], float)
        self.n0 = np.array([u["n0"] for u in units], float)
        self.k1 = np.array([u["k1"] for u in units], float)
        self.n1 = np.array([u["n1"] for u in units], float)
        logs = sorted({u["log"] for u in units})
        cases = sorted({u["case"] for u in units})
        self.log_of_case = {}
        for u in units:
            self.log_of_case[u["case"]] = u["log"]
        self.case_idx = np.array([cases.index(u["case"]) for u in units])
        self.cases_in_log = [[ci for ci, c in enumerate(cases) if self.log_of_case[c] == lg]
                             for lg in logs]
        self.units_in_case = [np.where(self.case_idx == ci)[0] for ci in range(len(cases))]
        self.n_logs, self.n_cases, self.n_units = len(logs), len(cases), len(units)
        g = {c: _nodes(q if c in self.comp else 1) for c in COMPONENTS}
        self.zL, self.wL = g["log"]
        self.zC, self.wC = g["case"]
        self.zS, self.wS = g["slope"]
        self.zU, self.wU = g["unit"]
        self.p = len(self.x_names)

    # parameter vector: beta (p) then log-sd for each active component
    def unpack(self, th):
        beta = th[: self.p]
        sd = dict.fromkeys(COMPONENTS, 0.0)
        for i, c in enumerate(self.comp):
            v = th[self.p + i]
            sd[c] = float(np.tanh(v)) if c == "corr" else float(np.exp(v))
        return beta, sd

    def loglik(self, th):
        beta, sd = self.unpack(th)
        e0 = self.X0 @ beta                      # (units,)
        e1 = self.X1 @ beta
        # grid axes: L, C, S, U
        zL = (sd["log"] * self.zL)[:, None, None, None]
        zC = (sd["case"] * self.zC)[None, :, None, None]
        rho = sd["corr"]
        zS = (sd["slope"] * (rho * self.zC[:, None] + np.sqrt(1 - rho ** 2) * self.zS[None, :]))[None, :, :, None]
        zU = (sd["unit"] * self.zU)[None, None, None, :]
        base = zL + zC + zU                      # (L, C, 1, U)
        wCS = self.wC[:, None] + self.wS[None, :]
        total = 0.0
        for lg_cases in self.cases_in_log:
            acc_L = np.zeros(len(self.zL))
            for ci in lg_cases:
                acc = 0.0
                for ui in self.units_in_case[ci]:
                    a0 = e0[ui] + base
                    a1 = e1[ui] + base + zS
                    ll = (self.k0[ui] * log_expit(a0) + (self.n0[ui] - self.k0[ui]) * log_expit(-a0)
                          + self.k1[ui] * log_expit(a1) + (self.n1[ui] - self.k1[ui]) * log_expit(-a1))
                    acc = acc + logsumexp(ll + self.wU[None, None, None, :], axis=3)   # (L, C, S)
                acc_L += logsumexp(acc + wCS[None, :, :], axis=(1, 2))               # (L,)
            total += logsumexp(acc_L + self.wL)
        return float(total)

    def fit(self, fix_inject=None, start=None):
        p, k = self.p, len(self.comp)
        th0 = np.zeros(p + k) if start is None else np.array(start, float)
        if start is None:
            th0[p:] = [0.0 if c == "corr" else np.log(0.8) for c in self.comp]
        free = np.ones(p + k, bool)
        if fix_inject is not None:
            th0[0] = fix_inject
            free[0] = False

        def nll(v):
            th = th0.copy()
            th[free] = v
            return -self.loglik(th)

        bounds = [(None, None)] * int(free[:p].sum()) + [(-3.0, 3.0) if c == "corr" else (-7.0, 2.5) for c in self.comp]
        best = None
        for meth in ("L-BFGS-B",):
            r = minimize(nll, th0[free], method=meth, bounds=bounds,
                         options=dict(maxiter=2000))
            if best is None or r.fun < best.fun:
                best = r
        th = th0.copy()
        th[free] = best.x
        return th, -best.fun

    def summary(self, alpha=0.05):
        th, ll = self.fit()
        _, ll0 = self.fit(fix_inject=0.0, start=th)
        lr = max(0.0, 2 * (ll - ll0))
        p = float(chi2.sf(lr, 1))
        crit = chi2.ppf(1 - alpha, 1) / 2
        b = th[0]
        if abs(b) > 7:      # (near-)complete separation: no finite interval
            _, sd = self.unpack(th)
            return dict(beta_inject=float(b), OR=float(np.exp(b)), OR_lo=np.nan,
                        OR_hi=np.nan, lr=float(lr), p=p, loglik=float(ll),
                        sd={c: sd[c] for c in self.comp}, theta=th.tolist(),
                        separated=True, n_logs=self.n_logs,
                        n_cases=self.n_cases, n_units=self.n_units)

        # The profile search can fail to settle when a variance component
        # sits at its bound (the effect varies so much between cases that
        # the likelihood is flat in beta). Cap the number of refits; Step 2's
        # analysis needed at most 58 fits for both models together.
        budget = {"left": MAX_PROFILE_FITS}

        class _OutOfFits(Exception):
            pass

        def gap(v):
            if budget["left"] <= 0:
                raise _OutOfFits
            budget["left"] -= 1
            _, llv = self.fit(fix_inject=v, start=th)
            return (ll - llv) - crit

        lo = hi = np.nan
        ci_found = True
        try:
            step = 0.5
            a = b - step
            while gap(a) < 0 and a > b - 8:
                a -= step
            lo = brentq(gap, a, b, xtol=1e-3)
            a = b + step
            while gap(a) < 0 and a < b + 8:
                a += step
            hi = brentq(gap, b, a, xtol=1e-3)
        except ValueError:
            pass
        except _OutOfFits:
            lo = hi = np.nan
            ci_found = False
        _, sd = self.unpack(th)
        at_bound = [c for i, c in enumerate(self.comp)
                    if c != "corr" and th[self.p + i] >= 2.5 - 1e-3]
        return dict(beta_inject=float(b), OR=float(np.exp(b)),
                    OR_lo=float(np.exp(lo)), OR_hi=float(np.exp(hi)),
                    ci_found=ci_found, sd_at_bound=at_bound,
                    lr=float(lr), p=p, loglik=float(ll),
                    sd={c: sd[c] for c in self.comp}, theta=th.tolist(),
                    n_logs=self.n_logs, n_cases=self.n_cases, n_units=self.n_units)
