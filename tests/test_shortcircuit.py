import numpy as np
import pytest

from gridsolve.io import load_case
from gridsolve.loadflow import run_loadflow
from gridsolve.model import Branch, Bus, BusType, Generator, Load, Network
from gridsolve.shortcircuit import fault_ybus, three_phase_faults, zbus

from .conftest import CASE14, ROOT

FAULT3 = ROOT / "data" / "fault_3bus"

# ----------------------------------------------------------------------------
# Hand solution for data/fault_3bus (all values in pu on 100 MVA; 13.8 kV):
#
#   Lines 1-2, 1-3, 2-3: j0.1 each (a triangle). Generators: j0.2 at buses 1, 2.
#   Pre-fault voltage 1.0 pu everywhere (no load current).
#
#   Fault at bus 3. Convert the triangle to a star: each arm = (0.1*0.1)/0.3 = j0.0333.
#     From the star point N: to bus 1 via j0.0333 then gen j0.2 -> j0.2333; same via bus 2.
#     These two paths are in parallel: j0.2333 / 2 = j0.11667.
#     Add the arm N-3: Z33 = j0.11667 + j0.03333 = j0.15
#     I_f = 1 / j0.15 = -j6.6667 pu  ->  |I_f| = 6.6667 pu, 666.67 MVA
#     By symmetry each generator supplies half: 3.3333 pu, so
#     V1 = V2 = 1 - 0.2 * 3.3333 = 0.3333 pu during the fault; V3 = 0.
#
#   Fault at bus 1. Bus 3 has no source, so lines 1-3 and 3-2 are in series
#   (j0.2) and parallel with line 1-2 (j0.1): j0.1*j0.2/j0.3 = j0.06667.
#     Path to gen 2: j0.06667 + j0.2 = j0.26667. Parallel with gen 1 (j0.2):
#     Z11 = 0.2 * 0.26667 / 0.46667 = j0.114286
#     I_f = 1 / 0.114286 = 8.75 pu  (875 MVA). Bus 2 is the mirror image: 8.75 pu.
#
#   kA: I_base = 100 MVA / (sqrt(3) * 13.8 kV) = 4.18370 kA
#     bus 3: 6.6667 * 4.18370 = 27.891 kA;  buses 1, 2: 8.75 * 4.18370 = 36.607 kA
# ----------------------------------------------------------------------------


def test_hand_solved_zbus_diagonal():
    z = zbus(load_case(FAULT3))
    np.testing.assert_allclose(np.diag(z), [0.8j / 7, 0.8j / 7, 0.15j], atol=1e-12)  # 0.8/7 = 0.114286
    assert z[0, 2] == pytest.approx(0.1j)  # 1 pu injected at bus 3 raises bus 1 by 0.5*0.2 = 0.1
    assert np.allclose(z, z.T)


def test_hand_solved_fault_currents_mva_ka():
    faults = {f.bus_id: f for f in three_phase_faults(load_case(FAULT3))}
    assert abs(faults[3].i_fault_pu) == pytest.approx(20 / 3)
    assert faults[3].i_fault_pu == pytest.approx(-20j / 3)  # lags the 1.0 pu pre-fault voltage by 90 deg
    assert faults[3].fault_mva == pytest.approx(2000 / 3)
    assert faults[3].fault_ka == pytest.approx(27.891, abs=1e-3)
    for b in (1, 2):
        assert abs(faults[b].i_fault_pu) == pytest.approx(8.75)
        assert faults[b].fault_mva == pytest.approx(875.0)
        assert faults[b].fault_ka == pytest.approx(36.607, abs=1e-3)


def test_hand_solved_post_fault_voltages():
    f3 = {f.bus_id: f for f in three_phase_faults(load_case(FAULT3))}[3]
    np.testing.assert_allclose(f3.v_post_pu, [1 / 3, 1 / 3, 0], atol=1e-12)


def test_fault_impedance_reduces_current():
    f3 = {f.bus_id: f for f in three_phase_faults(load_case(FAULT3), z_fault_pu=0.05j)}[3]
    assert abs(f3.i_fault_pu) == pytest.approx(1 / 0.2)  # 1 / (0.15 + 0.05)


def test_machine_base_conversion():
    # X'' = 0.1 pu on a 50 MVA machine = 0.2 pu on the 100 MVA system base.
    net = load_case(FAULT3)
    net.generators = [Generator(g.bus_id, 0, vset_pu=1, mbase_mva=50, xdpp_pu=0.1) for g in net.generators]
    assert abs(three_phase_faults(net)[2].i_fault_pu) == pytest.approx(20 / 3)


def test_loads_as_constant_impedance():
    # Gen at bus 1 (X'' = 0.2), line j0.1 to bus 2, 50 MW load at bus 2.
    # At 1.0 pu, the load is an admittance of 0.5 pu (an impedance of 2 ohm-pu).
    # Fault at bus 1: Z_th = j0.2 || (j0.1 + 2.0)
    net = Network(
        100,
        [Bus(1, BusType.SLACK, base_kv=13.8), Bus(2, BusType.PQ, base_kv=13.8)],
        [Branch(1, 2, 0, 0.1)],
        [Generator(1, 0, vset_pu=1, xdpp_pu=0.2)],
        [Load(2, 50, 0)],
    )
    za, zb = 0.2j, 2 + 0.1j
    expected = 1 / (za * zb / (za + zb))
    with_load = three_phase_faults(net, loads_as_impedance=True)[0]
    without = three_phase_faults(net)[0]
    assert with_load.i_fault_pu == pytest.approx(expected)
    assert abs(without.i_fault_pu) == pytest.approx(5.0)  # radial: only the generator, 1/0.2


def test_missing_reactance_is_an_error():
    with pytest.raises(ValueError, match="subtransient"):
        fault_ybus(load_case(CASE14, assumptions=False))


def test_case14_prefault_from_loadflow_runs():
    net = load_case(CASE14)
    flat = three_phase_faults(net)
    lf = three_phase_faults(net, prefault=run_loadflow(net))
    assert len(flat) == len(lf) == 14
    # Using the actual pre-fault voltages (mostly above 1 pu here) changes currents by a few %.
    ratios = [abs(b.i_fault_pu) / abs(a.i_fault_pu) for a, b in zip(flat, lf)]
    assert all(0.9 < r < 1.15 for r in ratios)


def test_case14_pandapower_iec60909_sanity():
    # Sanity check only: IEC 60909 is a different method (voltage factor c = 1.1,
    # impedance correction factors K_G and K_T, no line charging), so results are
    # NOT expected to match exactly. The comparison script reports and explains
    # the differences; here we only check they are of the same order.
    pytest.importorskip("pandapower")
    from validation.compare_shortcircuit import compare_shortcircuit

    cmp = compare_shortcircuit(load_case(CASE14))
    # Measured with the pinned versions: (a) 13.43 %, (b) 8.19 %, (c) 4.41 %.
    # The bounds below only guard against a regression making things much worse.
    assert cmp["max_rel_diff_matched"] < 0.10
    assert cmp["max_rel_diff_kg"] < 0.05
    assert cmp["max_rel_diff_kg"] < cmp["max_rel_diff_matched"] < cmp["max_rel_diff_classical"]
