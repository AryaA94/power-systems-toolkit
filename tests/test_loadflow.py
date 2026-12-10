from dataclasses import replace

import numpy as np
import pytest

from gridsolve.io import load_case
from gridsolve.loadflow import (
    LoadFlowDidNotConverge,
    calc_pq,
    initial_voltage,
    jacobian,
    run_loadflow,
)
from gridsolve.model import BusType, Generator, Load
from gridsolve.ybus import build_ybus

from .conftest import CASE14, THREE_BUS

# Saadat, Power System Analysis (2nd ed.), Example 6.7: published solution.
V2_BOOK = 0.98 - 0.06j
V3_BOOK = 1.00 - 0.05j


def test_published_answer_is_consistent_with_the_data():
    # Independent of the solver: put the book's voltages into Ybus and check the
    # bus injections equal the given loads. S_i = V_i * conj(sum_k Y_ik V_k).
    net = load_case(THREE_BUS)
    v = np.array([1.05, V2_BOOK, V3_BOOK])
    s = v * np.conj(build_ybus(net) @ v)
    assert s[1] == pytest.approx(-2.566 - 1.102j, abs=1e-12)
    assert s[2] == pytest.approx(-1.386 - 0.452j, abs=1e-12)


def test_three_bus_textbook_solution():
    res = run_loadflow(load_case(THREE_BUS))
    assert res.converged
    assert res.v[1] == pytest.approx(V2_BOOK, abs=1e-9)
    assert res.v[2] == pytest.approx(V3_BOOK, abs=1e-9)
    # Slack injection from the solved voltages: 409.5 MW + j189.0 Mvar
    s1 = res.s_injection_pu[0] * 100
    assert s1 == pytest.approx(409.5 + 189.0j, abs=1e-6)


def test_three_bus_pv_variant():
    # Make bus 3 a PV bus holding the *known* solution magnitude |V3| = |1 - j0.05|,
    # with its load Q removed. The solver must find the same voltages, and the
    # generator at bus 3 must then supply exactly the 45.2 Mvar that was removed.
    net = load_case(THREE_BUS)
    net.buses[2] = replace(net.buses[2], bus_type=BusType.PV)
    net.generators.append(Generator(3, p_mw=0.0, vset_pu=abs(V3_BOOK)))
    net.loads = [ld if ld.bus_id != 3 else Load(3, 138.6, 0.0) for ld in net.loads]
    res = run_loadflow(net)
    assert res.v[1] == pytest.approx(V2_BOOK, abs=1e-9)
    assert res.v[2] == pytest.approx(V3_BOOK, abs=1e-9)
    q3_mvar = res.s_injection_pu[2].imag * 100  # net injection = gen Q - load Q(=0)
    assert q3_mvar == pytest.approx(-45.2, abs=1e-6)


def test_flat_start():
    v0 = initial_voltage(load_case(CASE14))
    assert np.all(np.angle(v0) == 0)
    assert v0[0] == 1.06 and v0[1] == 1.045 and v0[3] == 1.0  # slack, PV, PQ


def test_jacobian_matches_finite_differences():
    net = load_case(CASE14)
    ybus = build_ybus(net)
    rng = np.random.default_rng(0)
    v = (1 + 0.05 * rng.standard_normal(14)) * np.exp(1j * 0.1 * rng.standard_normal(14))
    pv = np.array([1, 2, 5, 7])
    pq = np.array([3, 4, 6, 8, 9, 10, 11, 12, 13])
    pvpq = np.concatenate([pv, pq])

    def f(x):
        va, vm = np.angle(v).copy(), np.abs(v).copy()
        va[pvpq] = x[: len(pvpq)]
        vm[pq] = x[len(pvpq) :]
        p, q = calc_pq(ybus, vm * np.exp(1j * va))
        return np.concatenate([p[pvpq], q[pq]])

    x0 = np.concatenate([np.angle(v)[pvpq], np.abs(v)[pq]])
    h = 1e-7
    numeric = np.column_stack([(f(x0 + h * e) - f(x0 - h * e)) / (2 * h) for e in np.eye(len(x0))])
    np.testing.assert_allclose(jacobian(ybus, v, pvpq, pq), numeric, atol=1e-6)


def test_case14_converges_quadratically():
    res = run_loadflow(load_case(CASE14))
    assert res.converged and res.iterations <= 6
    errs = [e["max_mismatch_pu"] for e in res.log]
    assert errs[-1] < 1e-8
    # Quadratic convergence: near the end each error is roughly the square of the
    # previous one, so the log of the error at least ~doubles in magnitude.
    assert np.log10(errs[-1]) < 1.5 * np.log10(errs[-2])


def test_case14_close_to_values_printed_in_source_file():
    # The source file also stores the 1962 published solution (|V| to 3 decimals,
    # angle to 2). Those printed values are NOT an exact solution of the printed
    # data: gridsolve and pandapower both differ from them by up to 0.0013 pu and
    # 0.017 deg (bus 4), while agreeing with each other to ~1e-15. So this is only
    # a loose sanity check; pandapower is the real validation.
    net = load_case(CASE14)
    res = run_loadflow(net)
    vm_pub = np.array([b.vm_pu for b in net.buses])
    va_pub = np.array([b.va_deg for b in net.buses])
    assert np.max(np.abs(res.vm - vm_pub)) < 0.002
    assert np.max(np.abs(res.va_deg - va_pub)) < 0.02


def test_case14_matches_pandapower():
    pytest.importorskip("pandapower")
    from validation.compare_pandapower import compare_loadflow

    cmp = compare_loadflow(load_case(CASE14))
    assert cmp["max_dvm_pu"] < 1e-8
    assert cmp["max_dva_deg"] < 1e-6


def test_non_convergence_raises():
    net = load_case(THREE_BUS)
    net.loads = [Load(2, 25660.0, 11020.0), Load(3, 138.6, 45.2)]  # 100x the load: no solution
    with pytest.raises(LoadFlowDidNotConverge):
        run_loadflow(net, max_iter=10)
    res = run_loadflow(net, max_iter=10, raise_on_failure=False)
    assert not res.converged and len(res.log) == 11
