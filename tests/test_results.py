from dataclasses import replace

import numpy as np
import pytest

from gridsolve.io import load_case
from gridsolve.loadflow import run_loadflow
from gridsolve.plotting import plot_single_line, plot_voltage_profile
from gridsolve.results import (
    branch_table,
    branch_table_md,
    bus_table,
    bus_table_md,
    overloads,
    total_losses,
    voltage_violations,
)

from .conftest import CASE14, THREE_BUS


@pytest.fixture(scope="module")
def res14():
    return run_loadflow(load_case(CASE14))


def test_power_balance_active(res14):
    # Generation - load = branch I^2R losses (no conductance shunts in this case).
    buses = bus_table(res14)
    p_gen = sum(r.p_gen_mw for r in buses)
    p_load = sum(r.p_load_mw for r in buses)
    p_loss, _ = total_losses(res14)
    assert p_load == pytest.approx(259.0)
    assert p_gen - p_load == pytest.approx(p_loss, abs=1e-6)


def test_power_balance_reactive_includes_shunt(res14):
    # Q gen - Q load = branch Q losses - Mvar produced by the bus-9 capacitor (19 Mvar * |V9|^2).
    buses = bus_table(res14)
    q_gen = sum(r.q_gen_mvar for r in buses)
    q_load = sum(r.q_load_mvar for r in buses)
    _, q_loss = total_losses(res14)
    q_cap = 19.0 * res14.vm[8] ** 2
    assert q_gen - q_load == pytest.approx(q_loss - q_cap, abs=1e-6)


def test_branch_flows_balance_at_every_bus(res14):
    # Kirchhoff at each bus: injection = sum of flows leaving on its branches + shunt.
    flows = {b: 0j for b in res14.net.bus_ids}
    for r in branch_table(res14):
        flows[r.from_bus] += complex(r.p_from_mw, r.q_from_mvar)
        flows[r.to_bus] += complex(r.p_to_mw, r.q_to_mvar)
    s_inj = res14.s_injection_pu * 100
    for k, b in enumerate(res14.net.buses):
        shunt = complex(b.gs_mw, -b.bs_mvar) * res14.vm[k] ** 2  # power absorbed by the shunt
        assert s_inj[k] == pytest.approx(flows[b.bus_id] + shunt, abs=1e-8)


def test_three_bus_slack_and_losses():
    res = run_loadflow(load_case(THREE_BUS))
    rows = bus_table(res)
    assert rows[0].p_gen_mw == pytest.approx(409.5, abs=1e-6)
    assert rows[0].q_gen_mvar == pytest.approx(189.0, abs=1e-6)
    p_loss, q_loss = total_losses(res)
    # 409.5 - (256.6 + 138.6) = 14.3 MW;  189.0 - (110.2 + 45.2) = 33.6 Mvar
    assert p_loss == pytest.approx(14.3, abs=1e-6)
    assert q_loss == pytest.approx(33.6, abs=1e-6)


def test_branch_flows_match_pandapower(res14):
    pp = pytest.importorskip("pandapower")
    from validation.pp_adapter import to_pandapower

    pnet = to_pandapower(res14.net)
    pp.runpp(pnet, init="flat", tolerance_mva=1e-10, numba=False)
    ref = {}
    for i, row in pnet.line.iterrows():
        r = pnet.res_line.loc[i]
        ref[(row.from_bus, row.to_bus)] = (r.p_from_mw, r.q_from_mvar, r.p_to_mw, r.q_to_mvar)
    for i, row in pnet.trafo.iterrows():
        r = pnet.res_trafo.loc[i]
        ref[(row.hv_bus, row.lv_bus)] = (r.p_hv_mw, r.q_hv_mvar, r.p_lv_mw, r.q_lv_mvar)
    rows = branch_table(res14)
    assert len(ref) == len(rows) == 20
    for r in rows:
        assert (r.p_from_mw, r.q_from_mvar, r.p_to_mw, r.q_to_mvar) == pytest.approx(
            ref[(r.from_bus, r.to_bus)], abs=1e-6
        )


def test_voltage_check_flags_exactly_the_buses_outside_limits(res14):
    viol = voltage_violations(res14, 0.95, 1.05)
    expected = [b for b, v in zip(res14.net.bus_ids, res14.vm) if v > 1.05 or v < 0.95]
    assert [b for b, _, _ in viol] == expected
    assert all(kind == "high" for _, _, kind in viol)
    # Configurable: with the case's own 0.94-1.06 limits only buses 6, 7 and 8 exceed.
    assert [b for b, _, _ in voltage_violations(res14, 0.94, 1.06)] == [6, 7, 8]
    assert voltage_violations(res14, 0.5, 1.5) == []


def test_low_voltage_is_flagged():
    net = load_case(THREE_BUS)
    res = run_loadflow(net)  # V2 = 0.9818, V3 = 1.0012
    assert voltage_violations(res, 0.99, 1.05) == [(2, pytest.approx(abs(0.98 - 0.06j)), "low")]


def test_overload_uses_rating_and_skips_unrated():
    net = load_case(THREE_BUS)
    net.branches = [replace(b, rate_mva=100.0) if (b.from_bus, b.to_bus) == (1, 2) else b for b in net.branches]
    res = run_loadflow(net)
    rows = {(r.from_bus, r.to_bus): r for r in branch_table(res)}
    assert rows[(1, 3)].loading_pct is None  # no rating -> not checked
    s12 = complex(rows[(1, 2)].p_from_mw, rows[(1, 2)].q_from_mvar)
    s21 = complex(rows[(1, 2)].p_to_mw, rows[(1, 2)].q_to_mvar)
    assert rows[(1, 2)].loading_pct == pytest.approx(max(abs(s12), abs(s21)))  # rating = 100 MVA
    assert [(r.from_bus, r.to_bus) for r in overloads(res)] == [(1, 2)]


def test_tables_and_plots_render(res14, tmp_path):
    assert bus_table_md(res14).count("\n") == 15  # header + rule + 14 buses
    assert "assumed" in branch_table_md(res14)
    plot_single_line(res14, str(tmp_path / "sld.png"))
    plot_voltage_profile(res14, str(tmp_path / "vp.png"))
    assert (tmp_path / "sld.png").stat().st_size > 10_000
    assert (tmp_path / "vp.png").stat().st_size > 5_000
