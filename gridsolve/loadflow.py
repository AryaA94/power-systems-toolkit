"""Newton-Raphson load flow in polar coordinates.

Unknowns
    theta_i for every bus except the slack          (angle)
    |V_i|   for every PQ bus                        (magnitude)
PV buses have a known |V| (the generator set point); the slack bus has both
known. That leaves 2*n_pq + n_pv equations and the same number of unknowns.

Power balance at bus i (the "power flow equations"):
    P_i = |V_i| * sum_k |V_k| (G_ik cos(theta_ik) + B_ik sin(theta_ik))
    Q_i = |V_i| * sum_k |V_k| (G_ik sin(theta_ik) - B_ik cos(theta_ik))
with Y_ik = G_ik + jB_ik and theta_ik = theta_i - theta_k.

Each iteration solves the linearised problem
    | J1  J2 | | d_theta |   | dP |
    | J3  J4 | |  d|V|   | = | dQ |
where dP, dQ are the mismatches (specified minus calculated) and
    J1 = dP/dtheta, J2 = dP/d|V|, J3 = dQ/dtheta, J4 = dQ/d|V|.
Newton's method converges quadratically near the solution: each iteration
roughly doubles the number of correct digits.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .model import BusType, Network
from .ybus import build_ybus


class LoadFlowDidNotConverge(RuntimeError):
    pass


@dataclass
class LoadFlowResult:
    net: Network
    ybus: np.ndarray
    v: np.ndarray  # complex bus voltages, per unit, in net.buses order
    converged: bool
    iterations: int
    log: list[dict] = field(default_factory=list)  # one entry per iteration
    tolerance: float = 1e-8

    @property
    def vm(self) -> np.ndarray:
        return np.abs(self.v)

    @property
    def va_deg(self) -> np.ndarray:
        return np.degrees(np.angle(self.v))

    @property
    def s_injection_pu(self) -> np.ndarray:
        """Net complex power injected at each bus (generation - load), per unit."""
        return self.v * np.conj(self.ybus @ self.v)


def specified_injections(net: Network) -> tuple[np.ndarray, np.ndarray]:
    """Specified P and Q injections (generation minus load), per unit."""
    idx = net.index()
    p = np.zeros(net.n_bus)
    q = np.zeros(net.n_bus)
    for g in net.generators:
        if g.in_service:
            p[idx[g.bus_id]] += g.p_mw
            q[idx[g.bus_id]] += g.q_mvar
    for ld in net.loads:
        p[idx[ld.bus_id]] -= ld.p_mw
        q[idx[ld.bus_id]] -= ld.q_mvar
    return p / net.base_mva, q / net.base_mva


def initial_voltage(net: Network) -> np.ndarray:
    """Flat start: |V| = 1 pu at PQ buses, the generator set point at PV and
    slack buses, and every angle 0."""
    vset = {g.bus_id: g.vset_pu for g in net.generators if g.in_service}
    vm = np.array(
        [vset[b.bus_id] if b.bus_type in (BusType.SLACK, BusType.PV) else 1.0 for b in net.buses]
    )
    return vm.astype(complex)


def calc_pq(ybus: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    s = v * np.conj(ybus @ v)
    return s.real, s.imag


def jacobian(ybus: np.ndarray, v: np.ndarray, pvpq: np.ndarray, pq: np.ndarray) -> np.ndarray:
    """Analytical Jacobian, assembled from its four blocks.

    Element formulas (i = row bus, k = column bus, theta_ik = theta_i - theta_k):

      off-diagonal (i != k)
        dP_i/dtheta_k = |V_i||V_k| (G_ik sin theta_ik - B_ik cos theta_ik)
        dP_i/d|V_k|   = |V_i|      (G_ik cos theta_ik + B_ik sin theta_ik)
        dQ_i/dtheta_k = -|V_i||V_k|(G_ik cos theta_ik + B_ik sin theta_ik)
        dQ_i/d|V_k|   = |V_i|      (G_ik sin theta_ik - B_ik cos theta_ik)

      diagonal (i == k), using the calculated P_i and Q_i
        dP_i/dtheta_i = -Q_i - B_ii |V_i|^2
        dP_i/d|V_i|   =  P_i / |V_i| + G_ii |V_i|
        dQ_i/dtheta_i =  P_i - G_ii |V_i|^2
        dQ_i/d|V_i|   =  Q_i / |V_i| - B_ii |V_i|
    """
    n = len(v)
    vm = np.abs(v)
    va = np.angle(v)
    g = ybus.real
    b = ybus.imag
    p, q = calc_pq(ybus, v)

    dp_dth = np.zeros((n, n))
    dp_dvm = np.zeros((n, n))
    dq_dth = np.zeros((n, n))
    dq_dvm = np.zeros((n, n))
    for i in range(n):
        for k in range(n):
            if i == k:
                dp_dth[i, i] = -q[i] - b[i, i] * vm[i] ** 2
                dp_dvm[i, i] = p[i] / vm[i] + g[i, i] * vm[i]
                dq_dth[i, i] = p[i] - g[i, i] * vm[i] ** 2
                dq_dvm[i, i] = q[i] / vm[i] - b[i, i] * vm[i]
            elif ybus[i, k] != 0:
                t = va[i] - va[k]
                c, s = np.cos(t), np.sin(t)
                dp_dth[i, k] = vm[i] * vm[k] * (g[i, k] * s - b[i, k] * c)
                dp_dvm[i, k] = vm[i] * (g[i, k] * c + b[i, k] * s)
                dq_dth[i, k] = -vm[i] * vm[k] * (g[i, k] * c + b[i, k] * s)
                dq_dvm[i, k] = vm[i] * (g[i, k] * s - b[i, k] * c)

    j1 = dp_dth[np.ix_(pvpq, pvpq)]
    j2 = dp_dvm[np.ix_(pvpq, pq)]
    j3 = dq_dth[np.ix_(pq, pvpq)]
    j4 = dq_dvm[np.ix_(pq, pq)]
    return np.block([[j1, j2], [j3, j4]])


def run_loadflow(
    net: Network,
    tol: float = 1e-8,
    max_iter: int = 20,
    raise_on_failure: bool = True,
    verbose: bool = False,
) -> LoadFlowResult:
    """Solve the load flow with Newton-Raphson from a flat start.

    ``tol`` is the largest allowed |mismatch| in per unit (1e-8 pu = 1e-6 MW on
    a 100 MVA base). Generator Q limits are NOT enforced.
    """
    ybus = build_ybus(net)
    types = [b.bus_type for b in net.buses]
    pv = np.array([i for i, t in enumerate(types) if t is BusType.PV], dtype=int)
    pq = np.array([i for i, t in enumerate(types) if t is BusType.PQ], dtype=int)
    pvpq = np.concatenate([pv, pq])
    n_pvpq = len(pvpq)

    p_spec, q_spec = specified_injections(net)
    v = initial_voltage(net)
    vm = np.abs(v)
    va = np.angle(v)

    log: list[dict] = []
    converged = False
    it = 0
    while True:
        p_calc, q_calc = calc_pq(ybus, v)
        mismatch = np.concatenate([p_spec[pvpq] - p_calc[pvpq], q_spec[pq] - q_calc[pq]])
        worst = float(np.max(np.abs(mismatch))) if mismatch.size else 0.0
        log.append({"iteration": it, "max_mismatch_pu": worst})
        if verbose:
            print(f"iter {it:2d}  max |mismatch| = {worst:.3e} pu")
        if worst < tol:
            converged = True
            break
        if it >= max_iter:
            break

        jac = jacobian(ybus, v, pvpq, pq)
        dx = np.linalg.solve(jac, mismatch)
        va[pvpq] += dx[:n_pvpq]
        vm[pq] += dx[n_pvpq:]
        v = vm * np.exp(1j * va)
        it += 1

    result = LoadFlowResult(net, ybus, v, converged, it, log, tol)
    if not converged and raise_on_failure:
        raise LoadFlowDidNotConverge(
            f"no convergence after {it} iterations (max mismatch {log[-1]['max_mismatch_pu']:.3e} pu)"
        )
    return result
