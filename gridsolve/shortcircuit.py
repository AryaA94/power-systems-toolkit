"""Balanced three-phase (bolted) fault analysis with the bus impedance matrix.

Method (Thevenin + superposition):
  1. Build the fault-study admittance matrix: the network Ybus plus each
     machine as an admittance 1 / (jX''_d) from its bus to ground (an internal
     EMF behind subtransient reactance; the EMF itself is a source and does
     not appear in the matrix). Optionally add each load as a constant
     admittance y_L = conj(S_L) / |V_pre|^2.
  2. Zbus = inverse of that matrix. Z_kk is the Thevenin impedance seen at
     bus k; Z_ik tells how much bus i's voltage drops per unit current drawn at k.
  3. Fault at bus k through impedance Z_f (0 = bolted):
         I_f   = V_pre,k / (Z_kk + Z_f)
         V_i   = V_pre,i - Z_ik * I_f            (post-fault voltages)
  4. Fault MVA = |I_f| (pu) * S_base, i.e. sqrt(3) * V_nominal * I_f;
     fault kA = |I_f| * S_base / (sqrt(3) * kV_base).

Subtransient reactance is used because it governs the first few cycles after
the fault, when the current is largest: the current breakers must interrupt
and relays first see.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .loadflow import LoadFlowResult
from .model import Network
from .perunit import base_current_ka
from .ybus import build_ybus


@dataclass(frozen=True)
class FaultResult:
    bus_id: int
    i_fault_pu: complex
    fault_mva: float
    fault_ka: float | None  # None when the bus has no base kV
    v_post_pu: np.ndarray  # post-fault voltages at every bus (net.buses order)


def fault_ybus(
    net: Network,
    loads_as_impedance: bool = False,
    v_prefault: np.ndarray | None = None,
    include_shunts: bool = True,
) -> np.ndarray:
    """Ybus with machines (and optionally loads) added as shunt admittances.

    ``include_shunts=False`` drops line charging and bus shunts, as IEC 60909
    does; the default keeps the same network model as the load flow.
    """
    if include_shunts:
        ybus = build_ybus(net)
    else:
        from dataclasses import replace

        stripped = Network(
            net.base_mva,
            [replace(b, gs_mw=0.0, bs_mvar=0.0) for b in net.buses],
            [replace(br, b_pu=0.0) for br in net.branches],
            net.generators,
            net.loads,
            net.name,
        )
        ybus = build_ybus(stripped)
    idx = net.index()
    for g in net.generators:
        if not g.in_service:
            continue
        if g.xdpp_pu is None or g.xdpp_pu <= 0:
            raise ValueError(f"generator at bus {g.bus_id} has no subtransient reactance (xdpp_pu)")
        # X'' is given on the machine base; convert to the system base (same kV).
        x_sys = g.xdpp_pu * net.base_mva / g.mbase_mva
        ybus[idx[g.bus_id], idx[g.bus_id]] += 1.0 / (1j * x_sys)
    if loads_as_impedance:
        v = np.ones(net.n_bus, dtype=complex) if v_prefault is None else v_prefault
        for ld in net.loads:
            k = idx[ld.bus_id]
            s = complex(ld.p_mw, ld.q_mvar) / net.base_mva
            ybus[k, k] += np.conj(s) / abs(v[k]) ** 2
    return ybus


def zbus(net: Network, **kwargs) -> np.ndarray:
    return np.linalg.inv(fault_ybus(net, **kwargs))


def three_phase_faults(
    net: Network,
    prefault: LoadFlowResult | float = 1.0,
    loads_as_impedance: bool = False,
    z_fault_pu: complex = 0.0,
    include_shunts: bool = True,
) -> list[FaultResult]:
    """Bolted (or through ``z_fault_pu``) three-phase fault at every bus in turn.

    ``prefault`` is either a scalar voltage applied at every bus (the usual
    textbook simplification, 1.0 pu; IEC 60909 uses c = 1.1 for maximum
    currents) or a solved load flow whose voltages are used.
    """
    if isinstance(prefault, LoadFlowResult):
        v_pre = prefault.v.copy()
    else:
        v_pre = np.full(net.n_bus, complex(prefault))
    z = zbus(net, loads_as_impedance=loads_as_impedance, v_prefault=v_pre, include_shunts=include_shunts)

    out = []
    for k, bus in enumerate(net.buses):
        i_f = v_pre[k] / (z[k, k] + z_fault_pu)
        v_post = v_pre - z[:, k] * i_f
        ka = abs(i_f) * base_current_ka(bus.base_kv, net.base_mva) if bus.base_kv > 0 else None
        out.append(FaultResult(bus.bus_id, complex(i_f), float(abs(i_f) * net.base_mva), ka, v_post))
    return out


def faults_table_md(faults: list[FaultResult], kv: dict[int, float]) -> str:
    lines = [
        "| Bus | Assumed kV | I_f (pu) | Fault MVA | Fault kA (uses assumed kV) |",
        "|---:|---:|---:|---:|---:|",
    ]
    for f in faults:
        ka = f"{f.fault_ka:.2f}" if f.fault_ka is not None else "n/a"
        lines.append(f"| {f.bus_id} | {kv.get(f.bus_id, 0):g} | {abs(f.i_fault_pu):.3f} | {f.fault_mva:.1f} | {ka} |")
    return "\n".join(lines)


def branch_fault_currents(net: Network, fault: FaultResult) -> dict[tuple[int, int], complex]:
    """Current (pu) flowing from the from-bus into each in-service branch during ``fault``,
    from the post-fault voltages: I_f = Y_ff V_f + Y_ft V_t."""
    from .ybus import branch_admittances

    idx = net.index()
    out = {}
    for br in net.branches:
        if br.in_service:
            y_ff, y_ft, _, _ = branch_admittances(br)
            vf, vt = fault.v_post_pu[idx[br.from_bus]], fault.v_post_pu[idx[br.to_bus]]
            out[(br.from_bus, br.to_bus)] = complex(y_ff * vf + y_ft * vt)
    return out
