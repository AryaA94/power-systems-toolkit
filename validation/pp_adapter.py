"""Build a pandapower network from the same CSV data that gridsolve reads.

Both tools then solve *identical* input data, so any difference in results
comes from the solvers, not from different copies of the test case. The
conversion goes through MATPOWER's "ppc" array format, which pandapower
imports with ``pandapower.converter.from_ppc``.

pandapower is a development-only dependency: nothing in gridsolve/ imports it.
"""

from __future__ import annotations

import numpy as np

from gridsolve.model import BusType, Network

_TYPE = {BusType.PQ: 1, BusType.PV: 2, BusType.SLACK: 3}


def to_ppc(net: Network, base_kv_default: float = 1.0) -> dict:
    """MATPOWER-style case dict from a gridsolve Network."""
    load_p = {b.bus_id: 0.0 for b in net.buses}
    load_q = dict(load_p)
    for ld in net.loads:
        load_p[ld.bus_id] += ld.p_mw
        load_q[ld.bus_id] += ld.q_mvar

    bus = np.array(
        [
            [
                b.bus_id, _TYPE[b.bus_type], load_p[b.bus_id], load_q[b.bus_id], b.gs_mw, b.bs_mvar,
                1, 1.0, 0.0, b.base_kv or base_kv_default, 1, b.vmax_pu, b.vmin_pu,
            ]
            for b in net.buses
        ],
        dtype=float,
    )
    gen = np.array(
        [
            [g.bus_id, g.p_mw, g.q_mvar, g.qmax_mvar, g.qmin_mvar, g.vset_pu, g.mbase_mva, int(g.in_service),
             9999.0, -9999.0]
            for g in net.generators
        ],
        dtype=float,
    )
    branch = np.array(
        [
            [br.from_bus, br.to_bus, br.r_pu, br.x_pu, br.b_pu, br.rate_mva, br.rate_mva, br.rate_mva,
             0.0 if br.tap == 1.0 else br.tap, br.shift_deg, int(br.in_service), -360, 360]
            for br in net.branches
        ],
        dtype=float,
    )
    return {"version": "2", "baseMVA": net.base_mva, "bus": bus, "gen": gen, "branch": branch}


def to_pandapower(net: Network):
    """pandapower net built from the same data (requires pandapower)."""
    from pandapower.converter.pypower import from_ppc

    return from_ppc(to_ppc(net), f_hz=60, validate_conversion=False)
