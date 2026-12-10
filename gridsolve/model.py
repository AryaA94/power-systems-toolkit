"""Network data model.

All electrical quantities are stored the way the source data gives them:
powers in MW / Mvar, branch impedances in per unit on the system MVA base.
The solver converts powers to per unit when it needs them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class BusType(str, Enum):
    """How a bus is treated in the load flow.

    SLACK: |V| and angle are fixed (angle is the 0-degree reference). Its P
           and Q are unknowns: it supplies whatever the losses turn out to be.
    PV:    P and |V| are fixed (a generator holding its terminal voltage);
           Q and angle are unknowns.
    PQ:    P and Q are fixed (a load bus); |V| and angle are unknowns.
    """

    SLACK = "slack"
    PV = "pv"
    PQ = "pq"


@dataclass(frozen=True)
class Bus:
    bus_id: int
    bus_type: BusType
    name: str = ""
    base_kv: float = 0.0  # 0 means "not given"; needed only for kA / ohms
    vm_pu: float = 1.0  # value in the source file (see data/README.md)
    va_deg: float = 0.0
    gs_mw: float = 0.0  # shunt conductance, MW consumed at V = 1 pu
    bs_mvar: float = 0.0  # shunt susceptance, Mvar injected at V = 1 pu
    vmin_pu: float = 0.94
    vmax_pu: float = 1.06


@dataclass(frozen=True)
class Branch:
    """A line or transformer, modelled as a pi-equivalent.

    tap is the off-nominal turns ratio on the from side (1.0 for a line);
    shift_deg is a phase-shift angle (0 for an ordinary transformer).
    """

    from_bus: int
    to_bus: int
    r_pu: float
    x_pu: float
    b_pu: float = 0.0  # total line charging; B/2 goes at each end
    tap: float = 1.0
    shift_deg: float = 0.0
    in_service: bool = True
    rate_mva: float = 0.0  # 0 means "no rating given"

    @property
    def is_transformer(self) -> bool:
        return self.tap != 1.0 or self.shift_deg != 0.0


@dataclass(frozen=True)
class Generator:
    bus_id: int
    p_mw: float
    q_mvar: float = 0.0
    vset_pu: float = 1.0
    qmin_mvar: float = -9999.0
    qmax_mvar: float = 9999.0
    mbase_mva: float = 100.0
    in_service: bool = True
    xdpp_pu: float | None = None  # subtransient reactance; None if not given


@dataclass(frozen=True)
class Load:
    bus_id: int
    p_mw: float
    q_mvar: float


@dataclass
class Network:
    base_mva: float
    buses: list[Bus]
    branches: list[Branch]
    generators: list[Generator] = field(default_factory=list)
    loads: list[Load] = field(default_factory=list)
    name: str = ""

    # --- convenience lookups -------------------------------------------
    @property
    def n_bus(self) -> int:
        return len(self.buses)

    @property
    def bus_ids(self) -> list[int]:
        return [b.bus_id for b in self.buses]

    def index(self) -> dict[int, int]:
        """Map external bus number -> 0-based row/column in the matrices."""
        return {b.bus_id: i for i, b in enumerate(self.buses)}

    def bus(self, bus_id: int) -> Bus:
        for b in self.buses:
            if b.bus_id == bus_id:
                return b
        raise KeyError(f"no bus {bus_id}")
