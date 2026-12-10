# Assumptions

The IEEE 14-bus data gives impedances, loads and generator set points, but
**not** voltage levels, branch ratings or generator subtransient reactances.
Any result that needs those uses the values below. I chose them myself; none
comes from a data sheet or a utility. Every result that depends on them is
labelled "assumed" wherever it appears.

| # | Quantity | Assumed value | Used for | File |
|---|---|---|---|---|
| A1 | Nominal voltage, buses 1 to 5 (named "HV") | 138 kV | Converting per-unit current to kA | `data/case14/assumed_base_kv.csv` |
| A2 | Nominal voltage, buses 6 to 14 | 13.8 kV | Converting per-unit current to kA | `data/case14/assumed_base_kv.csv` |
| A3 | Branch ratings | 200 MVA for lines between buses 1 to 5; 100 MVA for the three tapped transformers (4-7, 4-9, 5-6); 50 MVA for every other branch | Loading check (M4) | `data/case14/assumed_branch_ratings.csv` |
| A4 | Subtransient reactance X''d of all five machines (buses 1, 2, 3, 6, 8) | 0.25 pu on the 100 MVA system base, resistance neglected | Short-circuit (M5) | `data/case14/assumed_gen_xdpp.csv` |
| A5 | Relay example: locations and settings | R_down on line 9-14 at bus 9, pickup 0.6 kA, time dial 1.0; R_up on line 7-9 at bus 7, pickup 1.7 kA (its time dial is *calculated*); margin 0.3 s; IEEE very inverse by default | Protection example (M6) | `scripts/run_protection.py` |
| A6 | Pre-fault conditions | 1.0 pu at every bus, loads neglected (flags exist to use load-flow voltages or loads as impedances) | Short-circuit (M5), protection (M6) | `scripts/run_shortcircuit.py` |

Why these values:
- **A1, A2.** The source labels buses 1 to 5 "HV" and the others "LV", "ZV"
  (a transformer star point) and "TV" (a condenser terminal). 138 kV and
  13.8 kV are common North American nominal voltages, picked so the kA numbers
  have a plausible size. Per-unit results do not depend on A1 or A2.
- **A3.** Round numbers by voltage class, chosen *before* looking at the load
  flow results, so they are not tuned to make the case look good or bad.
- **A5.** Each pickup is at least 1.5 times the base-case load-flow current in
  its branch (0.400 kA on line 9-14, 1.130 kA on line 7-9), so the relay does
  not trip on load, and well below the fault current it must detect. The
  script checks the 1.5x rule and stops if it fails. (My first choice of
  1.0 kA for R_up was below the 1.13 kA load current; that check caught it.) 0.3 s is a commonly quoted
  coordination time interval. The relays are not directional, which a real
  meshed network would need.
- **A6.** The usual textbook simplification. With flat pre-fault voltages and no
  loads, no current flows before the fault, so all fault currents scale
  together as fault impedance is added. `margins_over_fault_range` relies on this.
- **A4.** One round value for every machine, of the order often quoted for
  large synchronous machines. Fault currents scale with it, so treat the kA
  results as illustrative only.
