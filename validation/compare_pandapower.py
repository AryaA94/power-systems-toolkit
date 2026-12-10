"""Compare gridsolve's Newton-Raphson load flow with pandapower's runpp.

Run from the repo root:
    python -m validation.compare_pandapower

Both tools read the same CSV data (see validation/pp_adapter.py). pandapower
is run with a flat start, no generator Q limits enforced (matching gridsolve)
and a tight tolerance, so the remaining difference is numerical round-off.
"""

from __future__ import annotations

import numpy as np

from gridsolve.io import load_case
from gridsolve.loadflow import run_loadflow
from gridsolve.model import Network

from .pp_adapter import to_pandapower


def compare_loadflow(net: Network) -> dict:
    import pandapower as pp

    ours = run_loadflow(net)
    pnet = to_pandapower(net)
    pp.runpp(pnet, init="flat", tolerance_mva=1e-10, enforce_q_lims=False, numba=False)
    vm_pp = pnet.res_bus.loc[net.bus_ids, "vm_pu"].to_numpy()
    va_pp = pnet.res_bus.loc[net.bus_ids, "va_degree"].to_numpy()
    dvm = np.abs(ours.vm - vm_pp)
    dva = np.abs(ours.va_deg - va_pp)
    return {
        "ours": ours,
        "vm_pp": vm_pp,
        "va_pp": va_pp,
        "max_dvm_pu": float(dvm.max()),
        "max_dva_deg": float(dva.max()),
        "worst_vm_bus": net.bus_ids[int(dvm.argmax())],
        "worst_va_bus": net.bus_ids[int(dva.argmax())],
        "iterations_ours": ours.iterations,
    }


def main() -> None:
    net = load_case("data/case14")
    c = compare_loadflow(net)
    print("IEEE 14-bus load flow: gridsolve vs pandapower runpp (flat start, Q limits off)")
    print(f"{'bus':>4} {'|V| ours':>12} {'|V| pp':>12} {'angle ours':>12} {'angle pp':>12}")
    for k, bid in enumerate(net.bus_ids):
        print(f"{bid:>4} {c['ours'].vm[k]:12.6f} {c['vm_pp'][k]:12.6f} {c['ours'].va_deg[k]:12.4f} {c['va_pp'][k]:12.4f}")
    print(f"gridsolve iterations: {c['iterations_ours']}")
    print(f"max |V| difference:     {c['max_dvm_pu']:.2e} pu  (bus {c['worst_vm_bus']})")
    print(f"max angle difference:   {c['max_dva_deg']:.2e} deg (bus {c['worst_va_bus']})")


if __name__ == "__main__":
    main()
