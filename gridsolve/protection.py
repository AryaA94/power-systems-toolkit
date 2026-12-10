"""Inverse-time overcurrent relay curves (IEEE C37.112) and two-relay coordination.

EDUCATIONAL ONLY. This is not a protection study: real coordination also
needs CT ratios and saturation, instantaneous elements, breaker times,
directional elements in meshed networks, manufacturer curve tolerances,
and an engineer's review.

Trip time for a current I, pickup current I_p and time dial TD:

    t = TD * ( A / (M^p - 1) + B ),     M = I / I_p  (no trip for M <= 1)

Constants (IEEE C37.112). Cross-checked against two independent published
tables; I could not read the paywalled standard itself:
  * SEL technical paper, Table I, "constants to obtain three inverse-time
    characteristics according to IEEE C37.112": https://selinc.com/api/download/102555/
  * Schneider Electric ADVC Operations Manual, Appendix E "IEEE Inverse Time
    Protection Tables".

    curve                 A        B        p
    moderately inverse    0.0515   0.1140   0.02
    very inverse          19.61    0.491    2.0
    extremely inverse     28.2     0.1217   2.0
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Curve:
    name: str
    a: float
    b: float
    p: float


MODERATELY_INVERSE = Curve("IEEE moderately inverse", 0.0515, 0.1140, 0.02)
VERY_INVERSE = Curve("IEEE very inverse", 19.61, 0.491, 2.0)
EXTREMELY_INVERSE = Curve("IEEE extremely inverse", 28.2, 0.1217, 2.0)
CURVES = {"MI": MODERATELY_INVERSE, "VI": VERY_INVERSE, "EI": EXTREMELY_INVERSE}


@dataclass(frozen=True)
class Relay:
    name: str
    pickup_ka: float
    td: float
    curve: Curve

    def trip_time(self, current_ka):
        return trip_time(current_ka, self.pickup_ka, self.td, self.curve)


def trip_time(current_ka, pickup_ka: float, td: float, curve: Curve):
    """Operating time in seconds; np.inf where the current does not exceed pickup.
    Accepts a scalar or an array of currents."""
    if pickup_ka <= 0 or td <= 0:
        raise ValueError("pickup and time dial must be positive")
    m = np.asarray(current_ka, dtype=float) / pickup_ka
    with np.errstate(divide="ignore", invalid="ignore"):
        t = td * (curve.a / (m**curve.p - 1.0) + curve.b)
    t = np.where(m > 1.0, t, np.inf)
    return float(t) if t.ndim == 0 else t


def coordinate(
    downstream: Relay,
    upstream_pickup_ka: float,
    upstream_curve: Curve,
    i_down_ka: float,
    i_up_ka: float,
    margin_s: float = 0.3,
    name: str = "upstream",
) -> Relay:
    """Choose the upstream relay's time dial so it operates exactly ``margin_s``
    after the downstream relay for the design fault.

    i_down_ka / i_up_ka are the currents each relay sees for that fault (they
    differ in a meshed network). Solving t_up = t_down + margin for TD:

        TD_up = (t_down(i_down) + margin) / (A / (M_up^p - 1) + B)
    """
    t_down = downstream.trip_time(i_down_ka)
    if not np.isfinite(t_down):
        raise ValueError("downstream relay does not pick up at the design fault current")
    m_up = i_up_ka / upstream_pickup_ka
    if m_up <= 1.0:
        raise ValueError("upstream relay does not pick up at the design fault current")
    per_unit_td = upstream_curve.a / (m_up**upstream_curve.p - 1.0) + upstream_curve.b
    return Relay(name, upstream_pickup_ka, (t_down + margin_s) / per_unit_td, upstream_curve)


def margins_over_fault_range(
    downstream: Relay, upstream: Relay, i_down_ka: float, i_up_ka: float, n: int = 200
) -> tuple[np.ndarray, np.ndarray]:
    """Coordination margin t_up - t_down as the fault gets weaker.

    In a linear network with no pre-fault current (flat 1.0 pu pre-fault, no
    loads), adding fault impedance scales every branch current by the same
    factor k. So the design currents are scaled together by k from 1 down to
    the point where either relay stops picking up. Returns (k, margin_s).
    """
    k_min = max(downstream.pickup_ka / i_down_ka, upstream.pickup_ka / i_up_ka) * 1.001
    k = np.linspace(1.0, k_min, n)
    return k, upstream.trip_time(k * i_up_ka) - downstream.trip_time(k * i_down_ka)
