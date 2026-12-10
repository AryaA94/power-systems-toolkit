import math

import numpy as np
import pytest

from gridsolve.protection import (
    CURVES,
    EXTREMELY_INVERSE,
    MODERATELY_INVERSE,
    VERY_INVERSE,
    Relay,
    coordinate,
    margins_over_fault_range,
    trip_time,
)


def test_constants_match_cited_tables():
    # SEL paper Table I and Schneider ADVC manual Appendix E (both citing IEEE C37.112).
    assert (MODERATELY_INVERSE.a, MODERATELY_INVERSE.b, MODERATELY_INVERSE.p) == (0.0515, 0.1140, 0.02)
    assert (VERY_INVERSE.a, VERY_INVERSE.b, VERY_INVERSE.p) == (19.61, 0.491, 2.0)
    assert (EXTREMELY_INVERSE.a, EXTREMELY_INVERSE.b, EXTREMELY_INVERSE.p) == (28.2, 0.1217, 2.0)
    assert set(CURVES) == {"MI", "VI", "EI"}


def test_very_inverse_by_hand():
    # M = 2, TD = 1: t = 19.61 / (2^2 - 1) + 0.491 = 6.53667 + 0.491 = 7.02767 s
    assert trip_time(2.0, 1.0, 1.0, VERY_INVERSE) == pytest.approx(7.027667, rel=1e-6)


def test_extremely_inverse_by_hand():
    # M = 5, TD = 1: t = 28.2 / (25 - 1) + 0.1217 = 1.175 + 0.1217 = 1.2967 s
    assert trip_time(5.0, 1.0, 1.0, EXTREMELY_INVERSE) == pytest.approx(1.2967, rel=1e-9)


def test_moderately_inverse_by_hand():
    # M = 10, TD = 1: 10^0.02 = 1.047129, so t = 0.0515 / 0.047129 + 0.114 = 1.20676 s
    expected = 0.0515 / (10**0.02 - 1) + 0.114
    assert trip_time(10.0, 1.0, 1.0, MODERATELY_INVERSE) == pytest.approx(expected)
    assert expected == pytest.approx(1.20676, abs=1e-5)


def test_time_dial_scales_linearly_and_pickup_scales_current():
    base = trip_time(4.0, 1.0, 1.0, VERY_INVERSE)
    assert trip_time(4.0, 1.0, 0.5, VERY_INVERSE) == pytest.approx(base / 2)
    assert trip_time(8.0, 2.0, 1.0, VERY_INVERSE) == pytest.approx(base)  # same multiple M


def test_no_trip_at_or_below_pickup():
    assert math.isinf(trip_time(1.0, 1.0, 1.0, VERY_INVERSE))
    t = trip_time(np.array([0.5, 1.0, 1.5]), 1.0, 1.0, EXTREMELY_INVERSE)
    assert np.isinf(t[0]) and np.isinf(t[1]) and np.isfinite(t[2])


def test_curves_are_decreasing_in_current():
    i = np.logspace(0.01, 2, 200)
    for curve in CURVES.values():
        t = trip_time(i, 1.0, 1.0, curve)
        assert np.all(np.diff(t) < 0)


def test_coordination_hits_margin_exactly():
    down = Relay("down", 0.6, 1.0, VERY_INVERSE)
    up = coordinate(down, 1.0, VERY_INVERSE, i_down_ka=7.935, i_up_ka=5.291, margin_s=0.3)
    assert up.trip_time(5.291) - down.trip_time(7.935) == pytest.approx(0.3, abs=1e-12)
    # By hand: M_down = 7.935 / 0.6 = 13.225, M^2 = 174.901
    #          t_down = 19.61 / 173.901 + 0.491 = 0.112766 + 0.491 = 0.60377 s
    #          M_up = 5.291 / 1.0, M^2 = 27.9947
    #          per-TD time of R_up = 19.61 / 26.9947 + 0.491 = 0.726439 + 0.491 = 1.21744 s
    #          TD_up = (0.60377 + 0.3) / 1.21744 = 0.74235
    assert up.td == pytest.approx(0.74235, abs=1e-5)


@pytest.mark.parametrize("up_pickup", [1.0, 1.7])
@pytest.mark.parametrize("curve", list(CURVES.values()), ids=list(CURVES))
def test_margin_never_drops_below_target_for_weaker_faults(curve, up_pickup):
    down = Relay("down", 0.6, 1.0, curve)
    up = coordinate(down, up_pickup, curve, 7.935, 5.291, 0.3)
    k, m = margins_over_fault_range(down, up, 7.935, 5.291)
    assert m[0] == pytest.approx(0.3)
    assert np.all(m >= 0.3 - 1e-9)


def test_coordination_rejects_relay_that_does_not_pick_up():
    down = Relay("down", 0.6, 1.0, VERY_INVERSE)
    with pytest.raises(ValueError):
        coordinate(down, 10.0, VERY_INVERSE, 7.9, 5.3)
    with pytest.raises(ValueError):
        coordinate(Relay("d", 9.0, 1.0, VERY_INVERSE), 1.0, VERY_INVERSE, 7.9, 5.3)


def test_branch_currents_used_by_the_example():
    # The example's design currents come from the Zbus study, not typed in.
    from gridsolve.io import load_case
    from gridsolve.perunit import base_current_ka
    from gridsolve.shortcircuit import branch_fault_currents, three_phase_faults

    from .conftest import CASE14

    net = load_case(CASE14)
    f14 = three_phase_faults(net)[13]
    cur = branch_fault_currents(net, f14)
    ib = base_current_ka(13.8, 100)
    assert abs(cur[(9, 14)]) * ib == pytest.approx(7.935, abs=1e-3)
    assert abs(cur[(7, 9)]) * ib == pytest.approx(5.291, abs=1e-3)
    # Kirchhoff at the faulted bus: currents arriving at bus 14 add up to the fault current.
    arriving = cur[(9, 14)] + cur[(13, 14)]
    assert arriving == pytest.approx(f14.i_fault_pu, abs=1e-9)


def test_tcc_plot_renders(tmp_path):
    from gridsolve.plotting import plot_tcc

    down = Relay("down", 0.6, 1.0, VERY_INVERSE)
    up = coordinate(down, 1.0, VERY_INVERSE, 7.935, 5.291, 0.3)
    plot_tcc([down, up], str(tmp_path / "tcc.png"), [7.935, 5.291], 0.3,
             margin_curve=margins_over_fault_range(down, up, 7.935, 5.291))
    assert (tmp_path / "tcc.png").stat().st_size > 10_000
