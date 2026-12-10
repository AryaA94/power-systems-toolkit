"""Sanity-check gridsolve's Zbus fault currents against pandapower's IEC 60909.

Run from the repo root:
    python -m validation.compare_shortcircuit

This is NOT a validation in the strict sense. IEC 60909 is a standardised
engineering method that deliberately differs from the classical Zbus method:
  * it raises the source voltage by a factor c (c_max = 1.1 for these voltages);
  * it multiplies generator (K_G) and network-transformer (K_T) impedances by
    correction factors;
  * it ignores line charging, shunts and loads.
To separate those effects, gridsolve is run twice:
  (a) "classical": 1.0 pu pre-fault, line charging and shunts kept;
  (b) "IEC-like":  1.1 pu pre-fault, line charging and shunts removed;
  (c) as (b), plus every X''d multiplied by K_G = c_max / (1 + x''d sin(phi))
      = 1.1 (with cos(phi) = 1), which is what IEC 60909 does to generators.
What is left after (c) is mainly the transformer correction factor K_T and
other IEC details that gridsolve does not model; it is reported, not hidden.

Machine data given to pandapower is the same ASSUMED X''d = 0.25 pu on
100 MVA (assumptions.md, A4), resistance zero. The slack machine becomes a
pandapower "ext_grid" whose short-circuit power is set to 100 / 0.25 = 400 MVA.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from gridsolve.io import load_case
from gridsolve.model import Network
from gridsolve.shortcircuit import three_phase_faults

from .pp_adapter import to_pandapower


def _iec_net(net: Network):
    pnet = to_pandapower(net)
    x = {g.bus_id: g for g in net.generators}
    slack = x[int(pnet.ext_grid.bus.iloc[0])]
    pnet.ext_grid["s_sc_max_mva"] = net.base_mva / (slack.xdpp_pu * net.base_mva / slack.mbase_mva)
    pnet.ext_grid["rx_max"] = 0.0
    for i, row in pnet.gen.iterrows():
        g = x[int(row.bus)]
        pnet.gen.loc[i, "xdss_pu"] = g.xdpp_pu
        pnet.gen.loc[i, "rdss_ohm"] = 0.0
        pnet.gen.loc[i, "sn_mva"] = g.mbase_mva
        pnet.gen.loc[i, "cos_phi"] = 1.0  # unknown; 1.0 makes K_G as small as possible
        pnet.gen.loc[i, "vn_kv"] = pnet.bus.loc[row.bus, "vn_kv"]  # rated = nominal bus kV
    return pnet


def compare_shortcircuit(net: Network) -> dict:
    import pandapower.shortcircuit as sc

    pnet = _iec_net(net)
    sc.calc_sc(pnet, case="max", fault="3ph", ip=False, ith=False)
    ikss_pp = pnet.res_bus_sc.loc[net.bus_ids, "ikss_ka"].to_numpy()

    classical = np.array([f.fault_ka for f in three_phase_faults(net)])
    iec_like = np.array([f.fault_ka for f in three_phase_faults(net, prefault=1.1, include_shunts=False)])
    kg_net = Network(net.base_mva, net.buses, net.branches,
                     [replace(g, xdpp_pu=g.xdpp_pu * 1.1) for g in net.generators], net.loads, net.name)
    with_kg = np.array([f.fault_ka for f in three_phase_faults(kg_net, prefault=1.1, include_shunts=False)])
    rel_kg = (with_kg - ikss_pp) / ikss_pp
    rel_classical = (classical - ikss_pp) / ikss_pp
    rel_matched = (iec_like - ikss_pp) / ikss_pp
    return {
        "ikss_pp_ka": ikss_pp,
        "classical_ka": classical,
        "iec_like_ka": iec_like,
        "rel_classical": rel_classical,
        "rel_matched": rel_matched,
        "with_kg_ka": with_kg,
        "rel_kg": rel_kg,
        "max_rel_diff_kg": float(np.max(np.abs(rel_kg))),
        "max_rel_diff_classical": float(np.max(np.abs(rel_classical))),
        "max_rel_diff_matched": float(np.max(np.abs(rel_matched))),
    }


def main() -> None:
    import warnings

    warnings.filterwarnings("ignore", category=FutureWarning)
    net = load_case("data/case14")
    c = compare_shortcircuit(net)
    print("IEEE 14-bus 3-phase fault current (kA, uses ASSUMED kV and X''): gridsolve vs pandapower IEC 60909")
    print(f"{'bus':>4} {'pp IEC':>9} {'(a) 1.0':>9} {'diff %':>8} {'(b) 1.1':>9} {'diff %':>8} {'(c) +K_G':>9} {'diff %':>8}")
    for k, b in enumerate(net.bus_ids):
        print(f"{b:>4} {c['ikss_pp_ka'][k]:9.3f} {c['classical_ka'][k]:9.3f} {100*c['rel_classical'][k]:8.2f}"
              f" {c['iec_like_ka'][k]:9.3f} {100*c['rel_matched'][k]:8.2f}"
              f" {c['with_kg_ka'][k]:9.3f} {100*c['rel_kg'][k]:8.2f}")
    print(f"max |diff|, (a) classical (1.0 pu, charging kept):  {100*c['max_rel_diff_classical']:.2f} %")
    print(f"max |diff|, (b) IEC-like (1.1 pu, no charging):     {100*c['max_rel_diff_matched']:.2f} %")
    print(f"max |diff|, (c) (b) plus K_G = 1.1 on machines:     {100*c['max_rel_diff_kg']:.2f} %")


if __name__ == "__main__":
    main()
