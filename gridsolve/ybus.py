"""Bus admittance matrix (Ybus).

Ybus relates bus current injections to bus voltages, I = Ybus @ V. Each
branch is a pi-equivalent: a series admittance y = 1 / (r + jx) with half
of the total charging susceptance, jB/2, to ground at each end.

A transformer with an off-nominal tap t and phase shift theta is an ideal
transformer of complex ratio a = t * e^(j*theta) on the from side, in series
with y. Writing the two nodal equations for that circuit gives the 2x2
"branch admittance" block (the same convention MATPOWER and pandapower use):

    | I_f |   | (y + jB/2) / t^2         -y / conj(a) | | V_f |
    | I_t | = | -y / a                    y + jB/2    | | V_t |

For a plain line, t = 1 and theta = 0, which reduces to the familiar
    Y_ff = Y_tt = y + jB/2,  Y_ft = Y_tf = -y.

Ybus is assembled by adding each block into rows/columns (f, t), then adding
each bus shunt (Gs + jBs) / S_base on the diagonal.

Ybus is symmetric unless some branch has a phase shift (theta != 0), because
then -y / conj(a) != -y / a.
"""

from __future__ import annotations

import numpy as np

from .model import Branch, Network


def branch_admittances(br: Branch) -> tuple[complex, complex, complex, complex]:
    """Return (Y_ff, Y_ft, Y_tf, Y_tt) for one branch, in per unit."""
    y = 1.0 / complex(br.r_pu, br.x_pu)
    half_b = 0.5j * br.b_pu
    a = br.tap * np.exp(1j * np.deg2rad(br.shift_deg))
    y_ff = (y + half_b) / (br.tap**2)
    y_ft = -y / np.conj(a)
    y_tf = -y / a
    y_tt = y + half_b
    return complex(y_ff), complex(y_ft), complex(y_tf), complex(y_tt)


def build_ybus(net: Network) -> np.ndarray:
    """Dense n x n complex Ybus. Row/column order follows ``net.buses``."""
    idx = net.index()
    n = net.n_bus
    ybus = np.zeros((n, n), dtype=complex)

    for br in net.branches:
        if not br.in_service:
            continue
        f, t = idx[br.from_bus], idx[br.to_bus]
        y_ff, y_ft, y_tf, y_tt = branch_admittances(br)
        ybus[f, f] += y_ff
        ybus[f, t] += y_ft
        ybus[t, f] += y_tf
        ybus[t, t] += y_tt

    for bus in net.buses:
        i = idx[bus.bus_id]
        ybus[i, i] += complex(bus.gs_mw, bus.bs_mvar) / net.base_mva

    return ybus
