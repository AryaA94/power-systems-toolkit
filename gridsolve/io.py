"""Load a network from a folder of CSV files, and validate it.

Expected files in the case folder (see data/README.md for the column meanings):

    system.csv   key,value rows: name, base_mva
    bus.csv      bus_id,name,type,base_kv,vm_pu,va_deg,gs_mw,bs_mvar,vmin_pu,vmax_pu
    branch.csv   from_bus,to_bus,r_pu,x_pu,b_pu,tap,shift_deg,in_service,rate_mva
    gen.csv      bus_id,p_mw,q_mvar,vset_pu,qmin_mvar,qmax_mvar,mbase_mva,in_service
    load.csv     bus_id,p_mw,q_mvar

Optional assumption files (applied only when ``assumptions=True``). They are
kept apart from the source data so it is always clear which numbers are mine:

    assumed_base_kv.csv          bus_id,base_kv
    assumed_branch_ratings.csv   from_bus,to_bus,rate_mva
    assumed_gen_xdpp.csv         bus_id,xdpp_pu
"""

from __future__ import annotations

import csv
from collections import deque
from dataclasses import replace
from pathlib import Path

from .model import Branch, Bus, BusType, Generator, Load, Network


class NetworkValidationError(ValueError):
    """Raised when the input data cannot describe a solvable network."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("invalid network data:\n  - " + "\n  - ".join(problems))


def _read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = [
            {k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
            for row in csv.DictReader(f)
        ]
    return [r for r in rows if any(r.values())]


def _float(row: dict[str, str], key: str, default: float | None = None) -> float:
    text = row.get(key, "")
    if text == "":
        if default is None:
            raise ValueError(f"missing value for column '{key}' in row {row}")
        return default
    return float(text)


def _bool(row: dict[str, str], key: str, default: bool = True) -> bool:
    text = row.get(key, "").lower()
    if text == "":
        return default
    return text in ("1", "true", "yes")


def load_case(folder: str | Path, assumptions: bool = True, validate_network: bool = True) -> Network:
    """Read a case folder into a :class:`Network` (and validate it)."""
    folder = Path(folder)
    system = {r["key"]: r["value"] for r in _read_rows(folder / "system.csv")}

    buses = []
    for r in _read_rows(folder / "bus.csv"):
        try:
            bus_type = BusType(r["type"].lower())
        except ValueError:
            raise NetworkValidationError(
                [f"bus {r.get('bus_id')}: unknown type '{r['type']}' (use slack, pv or pq)"]
            ) from None
        buses.append(
            Bus(
                bus_id=int(r["bus_id"]),
                bus_type=bus_type,
                name=r.get("name", ""),
                base_kv=_float(r, "base_kv", 0.0),
                vm_pu=_float(r, "vm_pu", 1.0),
                va_deg=_float(r, "va_deg", 0.0),
                gs_mw=_float(r, "gs_mw", 0.0),
                bs_mvar=_float(r, "bs_mvar", 0.0),
                vmin_pu=_float(r, "vmin_pu", 0.94),
                vmax_pu=_float(r, "vmax_pu", 1.06),
            )
        )

    branches = []
    for r in _read_rows(folder / "branch.csv"):
        tap = _float(r, "tap", 1.0)
        branches.append(
            Branch(
                from_bus=int(r["from_bus"]),
                to_bus=int(r["to_bus"]),
                r_pu=_float(r, "r_pu"),
                x_pu=_float(r, "x_pu"),
                b_pu=_float(r, "b_pu", 0.0),
                tap=1.0 if tap == 0 else tap,  # MATPOWER convention: 0 means "line"
                shift_deg=_float(r, "shift_deg", 0.0),
                in_service=_bool(r, "in_service"),
                rate_mva=_float(r, "rate_mva", 0.0),
            )
        )

    gens = []
    gen_path = folder / "gen.csv"
    if gen_path.exists():
        for r in _read_rows(gen_path):
            gens.append(
                Generator(
                    bus_id=int(r["bus_id"]),
                    p_mw=_float(r, "p_mw", 0.0),
                    q_mvar=_float(r, "q_mvar", 0.0),
                    vset_pu=_float(r, "vset_pu", 1.0),
                    qmin_mvar=_float(r, "qmin_mvar", -9999.0),
                    qmax_mvar=_float(r, "qmax_mvar", 9999.0),
                    mbase_mva=_float(r, "mbase_mva", 100.0),
                    in_service=_bool(r, "in_service"),
                )
            )

    loads = []
    load_path = folder / "load.csv"
    if load_path.exists():
        for r in _read_rows(load_path):
            loads.append(Load(int(r["bus_id"]), _float(r, "p_mw"), _float(r, "q_mvar")))

    net = Network(
        base_mva=float(system.get("base_mva", 100.0)),
        buses=buses,
        branches=branches,
        generators=gens,
        loads=loads,
        name=system.get("name", folder.name),
    )
    if assumptions:
        apply_assumptions(net, folder)
    if validate_network:
        validate(net)
    return net


def apply_assumptions(net: Network, folder: str | Path) -> None:
    """Merge the optional assumed_*.csv files into the network (in place)."""
    folder = Path(folder)

    path = folder / "assumed_base_kv.csv"
    if path.exists():
        kv = {int(r["bus_id"]): float(r["base_kv"]) for r in _read_rows(path)}
        net.buses = [replace(b, base_kv=kv.get(b.bus_id, b.base_kv)) for b in net.buses]

    path = folder / "assumed_branch_ratings.csv"
    if path.exists():
        rate = {(int(r["from_bus"]), int(r["to_bus"])): float(r["rate_mva"]) for r in _read_rows(path)}
        net.branches = [
            replace(br, rate_mva=rate.get((br.from_bus, br.to_bus), br.rate_mva)) for br in net.branches
        ]

    path = folder / "assumed_gen_xdpp.csv"
    if path.exists():
        xdpp = {int(r["bus_id"]): float(r["xdpp_pu"]) for r in _read_rows(path)}
        net.generators = [replace(g, xdpp_pu=xdpp.get(g.bus_id, g.xdpp_pu)) for g in net.generators]


def validate(net: Network) -> None:
    """Check the network can be solved. Collects every problem, then raises."""
    problems: list[str] = []

    if not net.base_mva > 0:
        problems.append(f"base_mva must be positive, got {net.base_mva}")

    seen: set[int] = set()
    for b in net.buses:
        if b.bus_id in seen:
            problems.append(f"duplicate bus id {b.bus_id}")
        seen.add(b.bus_id)

    slacks = [b.bus_id for b in net.buses if b.bus_type is BusType.SLACK]
    if not slacks:
        problems.append("no slack bus: exactly one bus must have type 'slack'")
    elif len(slacks) > 1:
        problems.append(f"more than one slack bus: {slacks} (this solver supports exactly one)")

    def check_ref(what: str, bus_id: int) -> None:
        if bus_id not in seen:
            problems.append(f"{what} refers to unknown bus {bus_id}")

    for br in net.branches:
        check_ref(f"branch {br.from_bus}-{br.to_bus}", br.from_bus)
        check_ref(f"branch {br.from_bus}-{br.to_bus}", br.to_bus)
        if br.from_bus == br.to_bus:
            problems.append(f"branch {br.from_bus}-{br.to_bus} connects a bus to itself")
        if br.r_pu == 0 and br.x_pu == 0:
            problems.append(f"branch {br.from_bus}-{br.to_bus} has zero impedance")
        if br.tap <= 0:
            problems.append(f"branch {br.from_bus}-{br.to_bus} has non-positive tap {br.tap}")
    for g in net.generators:
        check_ref("generator", g.bus_id)
    for ld in net.loads:
        check_ref("load", ld.bus_id)

    gen_buses = {g.bus_id for g in net.generators if g.in_service}
    for b in net.buses:
        if b.bus_type in (BusType.SLACK, BusType.PV) and b.bus_id not in gen_buses:
            problems.append(f"bus {b.bus_id} is {b.bus_type.value} but has no in-service generator")

    if not problems:
        islands = find_islands(net)
        if len(islands) > 1:
            listed = "; ".join(str(sorted(i)) for i in islands)
            problems.append(f"network is split into {len(islands)} islands: {listed}")

    if problems:
        raise NetworkValidationError(problems)


def find_islands(net: Network) -> list[set[int]]:
    """Connected groups of buses, using in-service branches (breadth-first search)."""
    neighbours: dict[int, set[int]] = {b.bus_id: set() for b in net.buses}
    for br in net.branches:
        if br.in_service and br.from_bus in neighbours and br.to_bus in neighbours:
            neighbours[br.from_bus].add(br.to_bus)
            neighbours[br.to_bus].add(br.from_bus)

    islands: list[set[int]] = []
    unvisited = set(neighbours)
    for start in net.bus_ids:
        if start not in unvisited:
            continue
        island = {start}
        queue = deque([start])
        unvisited.discard(start)
        while queue:
            for nb in neighbours[queue.popleft()]:
                if nb in unvisited:
                    unvisited.discard(nb)
                    island.add(nb)
                    queue.append(nb)
        islands.append(island)
    return islands
