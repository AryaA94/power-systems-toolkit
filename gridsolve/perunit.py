"""Per-unit base conversions.

In a per-unit system every quantity is divided by a base value of the same
unit. Two bases are chosen freely for the whole system (here: three-phase
power S_base in MVA, and line-to-line voltage V_base in kV for each voltage
zone); the others follow from them:

    Z_base = V_base^2 / S_base               [ohm]   (kV^2 / MVA)
    I_base = S_base / (sqrt(3) * V_base)     [kA]    (MVA / kV)
    Y_base = 1 / Z_base                      [S]

Choosing V_base on each side of a transformer in the ratio of its windings
makes an ideal transformer disappear from the per-unit circuit, which is the
main reason the method is used.
"""

from __future__ import annotations

import math

SQRT3 = math.sqrt(3.0)


def base_impedance_ohm(base_kv: float, base_mva: float) -> float:
    """Z_base = kV^2 / MVA, in ohms."""
    _check_positive(base_kv=base_kv, base_mva=base_mva)
    return base_kv**2 / base_mva


def base_current_ka(base_kv: float, base_mva: float) -> float:
    """I_base = MVA / (sqrt(3) * kV), in kA (three-phase, line-to-line kV)."""
    _check_positive(base_kv=base_kv, base_mva=base_mva)
    return base_mva / (SQRT3 * base_kv)


def ohm_to_pu(z_ohm: complex, base_kv: float, base_mva: float) -> complex:
    return z_ohm / base_impedance_ohm(base_kv, base_mva)


def pu_to_ohm(z_pu: complex, base_kv: float, base_mva: float) -> complex:
    return z_pu * base_impedance_ohm(base_kv, base_mva)


def current_pu_to_ka(i_pu: float, base_kv: float, base_mva: float) -> float:
    return i_pu * base_current_ka(base_kv, base_mva)


def change_base(
    z_pu_old: complex,
    kv_old: float,
    mva_old: float,
    kv_new: float,
    mva_new: float,
) -> complex:
    """Re-express a per-unit impedance on a new base.

    z_new = z_old * (kV_old / kV_new)^2 * (MVA_new / MVA_old)
    (Same ohmic value, divided by a different base impedance.)
    """
    _check_positive(kv_old=kv_old, mva_old=mva_old, kv_new=kv_new, mva_new=mva_new)
    return z_pu_old * (kv_old / kv_new) ** 2 * (mva_new / mva_old)


def _check_positive(**values: float) -> None:
    for name, value in values.items():
        if not value > 0:
            raise ValueError(f"{name} must be positive, got {value!r}")
