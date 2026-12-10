import numpy as np
import pytest

from gridsolve.io import load_case
from gridsolve.model import Branch, Bus, BusType, Network
from gridsolve.ybus import branch_admittances, build_ybus

from .conftest import CASE14, THREE_BUS


def two_bus(branch: Branch, **bus2) -> Network:
    return Network(
        base_mva=100,
        buses=[Bus(1, BusType.SLACK), Bus(2, BusType.PQ, **bus2)],
        branches=[branch],
    )


def test_three_bus_ybus_by_hand():
    # Hand calculation (Saadat Example 6.7 network, 100 MVA base):
    #
    #   y12 = 1 / (0.02 + j0.04)   = (0.02 - j0.04)   / (0.02^2 + 0.04^2)    = (0.02 - j0.04) / 0.002     = 10 - j20
    #   y13 = 1 / (0.01 + j0.03)   = (0.01 - j0.03)   / (0.01^2 + 0.03^2)    = (0.01 - j0.03) / 0.001     = 10 - j30
    #   y23 = 1 / (0.0125 + j0.025)= (0.0125 - j0.025)/ (0.0125^2 + 0.025^2) = (0.0125 - j0.025)/0.00078125 = 16 - j32
    #
    #   Diagonal  = sum of admittances connected to the bus (no charging, no shunts):
    #     Y11 = y12 + y13 = 20 - j50
    #     Y22 = y12 + y23 = 26 - j52
    #     Y33 = y13 + y23 = 26 - j62
    #   Off-diagonal = minus the admittance between the two buses:
    #     Y12 = Y21 = -y12 = -10 + j20
    #     Y13 = Y31 = -y13 = -10 + j30
    #     Y23 = Y32 = -y23 = -16 + j32
    expected = np.array(
        [
            [20 - 50j, -10 + 20j, -10 + 30j],
            [-10 + 20j, 26 - 52j, -16 + 32j],
            [-10 + 30j, -16 + 32j, 26 - 62j],
        ]
    )
    ybus = build_ybus(load_case(THREE_BUS))
    np.testing.assert_allclose(ybus, expected, atol=1e-12)


def test_line_charging_half_at_each_end():
    # r = 0, x = 0.1, total B = 0.2:
    #   y = 1 / j0.1 = -j10;  B/2 = j0.1 at each end
    #   Y11 = Y22 = -j10 + j0.1 = -j9.9;  Y12 = Y21 = +j10
    ybus = build_ybus(two_bus(Branch(1, 2, 0.0, 0.1, b_pu=0.2)))
    np.testing.assert_allclose(ybus, [[-9.9j, 10j], [10j, -9.9j]], atol=1e-12)


def test_off_nominal_tap():
    # Ideal transformer 0.95:1 on the from side, x = 0.1:
    #   y = -j10
    #   Yff = y / t^2 = -j10 / 0.9025 = -j11.080332...
    #   Yft = Ytf = -y / t = j10 / 0.95 = j10.526316...
    #   Ytt = y = -j10
    ybus = build_ybus(two_bus(Branch(1, 2, 0.0, 0.1, tap=0.95)))
    np.testing.assert_allclose(
        ybus, [[-10j / 0.9025, 10j / 0.95], [10j / 0.95, -10j]], atol=1e-12
    )
    assert ybus[0, 0].imag == pytest.approx(-11.080332, abs=1e-6)


def test_bus_shunt_added_to_diagonal():
    # 5 MW + j19 Mvar of shunt at 1 pu on a 100 MVA base = 0.05 + j0.19 pu admittance.
    ybus = build_ybus(two_bus(Branch(1, 2, 0.0, 0.1), gs_mw=5, bs_mvar=19))
    assert ybus[1, 1] == pytest.approx(-10j + 0.05 + 0.19j)
    assert ybus[0, 0] == pytest.approx(-10j)


def test_out_of_service_branch_ignored():
    net = load_case(THREE_BUS)
    from dataclasses import replace

    net.branches[2] = replace(net.branches[2], in_service=False)  # drop 2-3
    ybus = build_ybus(net)
    assert ybus[1, 2] == 0 and ybus[1, 1] == pytest.approx(10 - 20j)


def test_symmetric_without_phase_shifters():
    ybus = build_ybus(load_case(CASE14))
    assert np.allclose(ybus, ybus.T)


def test_phase_shifter_breaks_symmetry():
    # y = -j10, a = 1 * e^(j30deg)
    #   Yft = -y / conj(a) = j10 * e^(+j30) -> angle 120 deg
    #   Ytf = -y / a       = j10 * e^(-j30) -> angle  60 deg
    _, y_ft, y_tf, _ = branch_admittances(Branch(1, 2, 0.0, 0.1, shift_deg=30))
    assert abs(y_ft) == pytest.approx(10) and np.degrees(np.angle(y_ft)) == pytest.approx(120)
    assert abs(y_tf) == pytest.approx(10) and np.degrees(np.angle(y_tf)) == pytest.approx(60)
    ybus = build_ybus(two_bus(Branch(1, 2, 0.0, 0.1, shift_deg=30)))
    assert not np.allclose(ybus, ybus.T)


def test_row_sums_equal_shunt_terms():
    # With every V = 1 pu, I = Ybus @ 1 only flows through shunt elements (series
    # branches carry nothing), so each row sum = that bus's B/2 terms + shunt.
    # This holds only where no taps are present (taps create a circulating term).
    net = load_case(THREE_BUS)
    assert np.allclose(build_ybus(net).sum(axis=1), 0)


def test_case14_matches_pandapower_ybus():
    pp = pytest.importorskip("pandapower")
    from validation.pp_adapter import to_pandapower

    net = load_case(CASE14)
    pnet = to_pandapower(net)
    pp.runpp(pnet, init="flat", numba=False)
    y_pp = pnet._ppc["internal"]["Ybus"].toarray()
    # pandapower keeps our bus numbers as its bus index; this lookup gives the
    # row of each bus in its internal matrices.
    rows = pnet._pd2ppc_lookups["bus"][net.bus_ids]
    np.testing.assert_allclose(build_ybus(net), y_pp[np.ix_(rows, rows)], atol=1e-9)
