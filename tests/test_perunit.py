import math

import pytest

from gridsolve import perunit as pu


def test_base_impedance_138kv_100mva():
    # Z_base = 138^2 / 100 = 19044 / 100 = 190.44 ohm
    assert pu.base_impedance_ohm(138, 100) == pytest.approx(190.44)


def test_base_current_138kv_100mva():
    # I_base = 100 MVA / (sqrt(3) * 138 kV) = 100 / 239.023 = 0.418370 kA
    assert pu.base_current_ka(138, 100) == pytest.approx(0.418370, rel=1e-5)


def test_ohm_pu_round_trip():
    z = complex(3.8088, 11.2681)  # ohm
    z_pu = pu.ohm_to_pu(z, 138, 100)
    assert z_pu == pytest.approx(complex(0.02, 0.05917), rel=1e-4)
    assert pu.pu_to_ohm(z_pu, 138, 100) == pytest.approx(z)


def test_change_of_base_machine_to_system():
    # A machine with X'' = 0.2 pu on its own 50 MVA, 13.8 kV rating, expressed on
    # a 100 MVA, 13.8 kV system base: 0.2 * (13.8/13.8)^2 * (100/50) = 0.4 pu.
    assert pu.change_base(0.2j, 13.8, 50, 13.8, 100) == pytest.approx(0.4j)


def test_change_of_base_voltage_ratio():
    # Same ohms, different kV base: 0.1 * (13.2/13.8)^2 = 0.091493...
    assert pu.change_base(0.1, 13.2, 100, 13.8, 100) == pytest.approx(0.1 * (13.2 / 13.8) ** 2)


def test_current_pu_to_ka():
    assert pu.current_pu_to_ka(5.0, 13.8, 100) == pytest.approx(5 * 100 / (math.sqrt(3) * 13.8))


@pytest.mark.parametrize("kv,mva", [(0, 100), (138, 0), (-1, 100)])
def test_rejects_non_positive_bases(kv, mva):
    with pytest.raises(ValueError):
        pu.base_impedance_ohm(kv, mva)
