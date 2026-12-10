"""Post-processing of a solved load flow: bus table, branch flows, losses,
voltage-limit and loading checks, and Markdown output.

Branch flows come straight from the branch's own 2x2 admittance block:
    I_f = Y_ff V_f + Y_ft V_t,   S_f = V_f * conj(I_f)   (power leaving the from bus)
    I_t = Y_tf V_f + Y_tt V_t,   S_t = V_t * conj(I_t)   (power leaving the to bus)
The branch loss is S_f + S_t. Its real part is the I^2 R loss. Its imaginary
part is the I^2 X absorbed minus the Mvar the line charging generates, so it
can be negative on a lightly loaded line.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .loadflow import LoadFlowResult
from .model import BusType
from .ybus import branch_admittances


@dataclass(frozen=True)
class BusRow:
    bus_id: int
    bus_type: str
    vm_pu: float
    va_deg: float
    p_gen_mw: float
    q_gen_mvar: float
    p_load_mw: float
    q_load_mvar: float


@dataclass(frozen=True)
class BranchRow:
    from_bus: int
    to_bus: int
    is_transformer: bool
    p_from_mw: float
    q_from_mvar: float
    p_to_mw: float
    q_to_mvar: float
    p_loss_mw: float
    q_loss_mvar: float
    rate_mva: float  # from the data (or an assumption file); 0 = no rating
    loading_pct: float | None  # max(|S_f|, |S_t|) / rate; None if no rating


def bus_table(res: LoadFlowResult) -> list[BusRow]:
    net = res.net
    base = net.base_mva
    p_load = {b.bus_id: 0.0 for b in net.buses}
    q_load = dict(p_load)
    for ld in net.loads:
        p_load[ld.bus_id] += ld.p_mw
        q_load[ld.bus_id] += ld.q_mvar

    s_inj = res.s_injection_pu * base  # = generation - load (shunts are inside Ybus)
    rows = []
    for k, b in enumerate(net.buses):
        has_gen = b.bus_type in (BusType.SLACK, BusType.PV) or any(
            g.bus_id == b.bus_id and g.in_service for g in net.generators
        )
        p_gen = s_inj[k].real + p_load[b.bus_id] if has_gen else 0.0
        q_gen = s_inj[k].imag + q_load[b.bus_id] if has_gen else 0.0
        rows.append(
            BusRow(b.bus_id, b.bus_type.value, float(res.vm[k]), float(res.va_deg[k]),
                   float(p_gen), float(q_gen), p_load[b.bus_id], q_load[b.bus_id])
        )
    return rows


def branch_table(res: LoadFlowResult) -> list[BranchRow]:
    net = res.net
    idx = net.index()
    base = net.base_mva
    rows = []
    for br in net.branches:
        if not br.in_service:
            continue
        vf, vt = res.v[idx[br.from_bus]], res.v[idx[br.to_bus]]
        y_ff, y_ft, y_tf, y_tt = branch_admittances(br)
        s_f = vf * np.conj(y_ff * vf + y_ft * vt) * base
        s_t = vt * np.conj(y_tf * vf + y_tt * vt) * base
        loss = s_f + s_t
        loading = 100.0 * max(abs(s_f), abs(s_t)) / br.rate_mva if br.rate_mva > 0 else None
        rows.append(
            BranchRow(br.from_bus, br.to_bus, br.is_transformer,
                      float(s_f.real), float(s_f.imag), float(s_t.real), float(s_t.imag),
                      float(loss.real), float(loss.imag), br.rate_mva, loading)
        )
    return rows


def total_losses(res: LoadFlowResult) -> tuple[float, float]:
    """Total branch losses (MW, Mvar)."""
    rows = branch_table(res)
    return sum(r.p_loss_mw for r in rows), sum(r.q_loss_mvar for r in rows)


def voltage_violations(res: LoadFlowResult, vmin: float = 0.95, vmax: float = 1.05) -> list[tuple[int, float, str]]:
    """Buses outside [vmin, vmax] pu, as (bus_id, |V|, 'low' or 'high')."""
    out = []
    for b, vm in zip(res.net.buses, res.vm, strict=True):
        if vm < vmin:
            out.append((b.bus_id, float(vm), "low"))
        elif vm > vmax:
            out.append((b.bus_id, float(vm), "high"))
    return out


def overloads(res: LoadFlowResult, limit_pct: float = 100.0) -> list[BranchRow]:
    """Branches loaded above ``limit_pct`` of their rating (ratings may be ASSUMED)."""
    return [r for r in branch_table(res) if r.loading_pct is not None and r.loading_pct > limit_pct]


# --------------------------------------------------------------------- Markdown
def _fmt(x: float, digits: int) -> str:
    """Fixed-point text that never prints '-0.000' for a round-off-sized negative."""
    text = f"{x:.{digits}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def _md(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---:" for _ in header) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def bus_table_md(res: LoadFlowResult) -> str:
    return _md(
        ["Bus", "Type", "V (pu)", "Angle (deg)", "P gen (MW)", "Q gen (Mvar)", "P load (MW)", "Q load (Mvar)"],
        [
            [str(r.bus_id), r.bus_type, _fmt(r.vm_pu, 4), _fmt(r.va_deg, 3),
             _fmt(r.p_gen_mw, 2) if r.bus_type != "pq" else "", _fmt(r.q_gen_mvar, 2) if r.bus_type != "pq" else "",
             _fmt(r.p_load_mw, 1), _fmt(r.q_load_mvar, 1)]
            for r in bus_table(res)
        ],
    )


def branch_table_md(res: LoadFlowResult, ratings_assumed: bool = True) -> str:
    rate_hdr = "Rating (MVA, assumed)" if ratings_assumed else "Rating (MVA)"
    load_hdr = "Loading % (of assumed rating)" if ratings_assumed else "Loading %"
    return _md(
        ["From", "To", "Kind", "P from (MW)", "Q from (Mvar)", "P to (MW)", "Q to (Mvar)",
         "P loss (MW)", "Q loss (Mvar)", rate_hdr, load_hdr],
        [
            [str(r.from_bus), str(r.to_bus), "xfmr" if r.is_transformer else "line",
             _fmt(r.p_from_mw, 2), _fmt(r.q_from_mvar, 2), _fmt(r.p_to_mw, 2), _fmt(r.q_to_mvar, 2),
             _fmt(r.p_loss_mw, 3), _fmt(r.q_loss_mvar, 3),
             f"{r.rate_mva:g}" if r.rate_mva else "n/a",
             _fmt(r.loading_pct, 1) if r.loading_pct is not None else "n/a"]
            for r in branch_table(res)
        ],
    )
