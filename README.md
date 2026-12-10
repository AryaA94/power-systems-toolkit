# Power Systems Toolkit (`gridsolve`)

[![CI](https://github.com/AryaA94/power-systems-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/AryaA94/power-systems-toolkit/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)

Newton-Raphson load flow, Zbus short-circuit analysis and IEEE C37.112 relay
curves, written from scratch in Python with numpy, and checked against hand
calculations, a textbook example and the independent open-source tool
[pandapower](https://www.pandapower.org/).

> **Self-taught, educational project.** I have not yet taken a power systems
> course. I learned these methods from textbooks (see [References](#references))
> and built this to understand them. It uses public test data and some values I
> had to assume (listed in [`assumptions.md`](assumptions.md)). It is not
> engineering software, and the protection example is **not a protection study**.

**How I built this:** I wrote my own first version of the solvers, then used
Claude as a coding partner to rewrite it into the cleaner, tested version in
this repo. I designed the project and its validation plan, checked the results,
and can explain every method in it.

![IEEE 14-bus single-line diagram coloured by solved bus voltage](docs/img/case14_sld.png)

## Quickstart

Clone to first result in five commands (Python 3.12 or newer):

```bash
git clone https://github.com/AryaA94/power-systems-toolkit
cd power-systems-toolkit
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt -e .
python scripts/run_loadflow.py
```

Then:

```bash
pytest                                     # run the test suite
python -m validation.compare_pandapower    # load flow vs pandapower
python scripts/run_shortcircuit.py         # fault MVA and kA at every bus
python -m validation.compare_shortcircuit  # fault currents vs pandapower IEC 60909
python scripts/run_protection.py           # two-relay coordination example
python scripts/fetch_case14.py --check     # re-download source data, verify SHA-256
```

## What it does

| Module | What it does |
|---|---|
| `gridsolve/perunit.py` | Base impedance, base current, ohm/pu conversion, change of base |
| `gridsolve/model.py`, `io.py` | Bus, Branch, Generator and Load classes. CSV loader that rejects duplicate buses, a missing or extra slack bus, unknown bus references, PV buses without a generator, zero-impedance branches and islands |
| `gridsolve/ybus.py` | Bus admittance matrix: series impedance, line charging (B/2 at each end), off-nominal taps, phase shifters, bus shunts |
| `gridsolve/loadflow.py` | Newton-Raphson in polar form: flat start, mismatch vector, analytical Jacobian (J1 to J4), slack/PV/PQ handling, iteration log |
| `gridsolve/results.py` | Bus table, branch P/Q flows at both ends, losses, voltage-limit check (configurable), loading check against assumed ratings |
| `gridsolve/shortcircuit.py` | Three-phase faults by Zbus: machines as EMF behind X''d, optional loads as constant impedance, fault MVA and kA, post-fault voltages, branch fault currents |
| `gridsolve/protection.py` | IEEE C37.112 moderately, very and extremely inverse curves; time-dial calculation for two series relays at a set margin |
| `gridsolve/plotting.py` | Single-line diagram coloured by voltage (networkx used for layout only), voltage profile, log-log time-current curves |

pandapower is a **development-only** dependency: nothing in `gridsolve/`
imports it. `validation/pp_adapter.py` builds a pandapower network from the
same CSV files, so both tools solve identical data.

## Results

Every number in this section is printed by a command shown next to it. Full
tables are in [`results/`](results/), and `tests/test_readme.py` fails if these
numbers drift from what the scripts produce.

### Load flow validation

| Check | Result | Command |
|---|---|---|
| Textbook 3-bus case (Saadat, Example 6.7): published V2 = 0.98 - j0.06, V3 = 1.00 - j0.05 pu | Reproduced to within 1e-9 pu | `pytest tests/test_loadflow.py` |
| IEEE 14-bus vs pandapower `runpp`, same data, flat start, Q limits off | **Max \|V\| difference below 1e-14 pu, max angle difference below 1e-12 deg** (round-off: the last digits vary by machine; e.g. 4.44e-16 pu and 2.66e-14 deg on the development machine, 5.33e-14 deg on a CI runner) | `python -m validation.compare_pandapower` |
| IEEE 14-bus branch flows vs pandapower `res_line` / `res_trafo` | All 20 branches agree to within 1e-6 MW and Mvar at both ends | `pytest tests/test_results.py` |
| IEEE 14-bus Ybus vs pandapower's internal Ybus | Every entry agrees to within 1e-9 | `pytest tests/test_ybus.py` |
| Analytical Jacobian vs finite differences | Agree to within 1e-6 | `pytest tests/test_loadflow.py` |

The differences from pandapower are at floating-point round-off level: both
tools solve the same equations to a tight tolerance. Newton-Raphson converged
in **4 iterations** from a flat start, with the largest mismatch falling
0.9219 → 0.1005 → 7.104e-04 → 5.978e-08 → 5.246e-15 pu, which shows quadratic
convergence.

The source file also stores the 1962 published voltages, rounded. Those
differ from *both* gridsolve and pandapower by up to 0.0013 pu and 0.017 deg
(bus 4), so the printed values are not an exact solution of the printed data.
That is why pandapower, not the printed values, is the reference.

### IEEE 14-bus load flow (`python scripts/run_loadflow.py`)

| Bus | Type | V (pu) | Angle (deg) | P gen (MW) | Q gen (Mvar) | P load (MW) | Q load (Mvar) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | slack | 1.0600 | 0.000 | 232.39 | -16.55 | 0.0 | 0.0 |
| 2 | pv | 1.0450 | -4.983 | 40.00 | 43.56 | 21.7 | 12.7 |
| 3 | pv | 1.0100 | -12.725 | 0.00 | 25.08 | 94.2 | 19.0 |
| 4 | pq | 1.0177 | -10.313 |  |  | 47.8 | -3.9 |
| 5 | pq | 1.0195 | -8.774 |  |  | 7.6 | 1.6 |
| 6 | pv | 1.0700 | -14.221 | 0.00 | 12.73 | 11.2 | 7.5 |
| 7 | pq | 1.0615 | -13.360 |  |  | 0.0 | 0.0 |
| 8 | pv | 1.0900 | -13.360 | 0.00 | 17.62 | 0.0 | 0.0 |
| 9 | pq | 1.0559 | -14.939 |  |  | 29.5 | 16.6 |
| 10 | pq | 1.0510 | -15.097 |  |  | 9.0 | 5.8 |
| 11 | pq | 1.0569 | -14.791 |  |  | 3.5 | 1.8 |
| 12 | pq | 1.0552 | -15.076 |  |  | 6.1 | 1.6 |
| 13 | pq | 1.0504 | -15.156 |  |  | 13.5 | 5.8 |
| 14 | pq | 1.0355 | -16.034 |  |  | 14.9 | 5.0 |

- Total generation 272.393 MW, total load 259.000 MW, total branch losses
  **13.393 MW** and 30.122 Mvar.
- **Voltage check (0.95 to 1.05 pu):** 9 buses are high (1, 6, 7, 8, 9, 10,
  11, 12, 13). This comes from the case itself: its generator set points are
  1.01 to 1.09 pu. With the case's own limits of 0.94 to 1.06 pu, buses 6, 7
  and 8 are high.
- **Loading check against assumed ratings:** no branch is above 100 %. The
  highest is branch 1-2 at 79.1 % of its **assumed** 200 MVA. Full branch table:
  [`results/loadflow.md`](results/loadflow.md).

![Bus voltage magnitudes against the 0.95 to 1.05 pu band](docs/img/case14_voltage_profile.png)

### Short-circuit (`python scripts/run_shortcircuit.py`)

**Uses assumed data:** X''d = 0.25 pu for every machine; 138 kV for buses 1
to 5 and 13.8 kV elsewhere. Pre-fault voltage 1.0 pu, loads neglected, bolted
three-phase fault.

| Check | Result | Command |
|---|---|---|
| Hand-solved 3-bus fault case (solution in the test comments) | Exact: 6.667 pu (27.891 kA) at bus 3, 8.75 pu (36.607 kA) at buses 1 and 2, V1 = 0.333 pu during the bus-3 fault | `pytest tests/test_shortcircuit.py` |
| IEEE 14-bus vs pandapower IEC 60909 (**sanity check only**, different method) | Max difference 13.43 % as computed; 8.19 % after matching c = 1.1 and removing line charging; 4.41 % after also applying the generator factor K_G = 1.1 | `python -m validation.compare_shortcircuit` |

| Bus | Assumed kV | I_f (pu) | Fault MVA | Fault kA (uses assumed kV) |
|---:|---:|---:|---:|---:|
| 1 | 138 | 10.779 | 1077.9 | 4.51 |
| 2 | 138 | 12.394 | 1239.4 | 5.19 |
| 3 | 138 | 9.284 | 928.4 | 3.88 |
| 4 | 138 | 10.604 | 1060.4 | 4.44 |
| 5 | 138 | 10.426 | 1042.6 | 4.36 |
| 6 | 13.8 | 7.619 | 761.9 | 31.88 |
| 7 | 13.8 | 6.762 | 676.2 | 28.29 |
| 8 | 13.8 | 6.487 | 648.7 | 27.14 |
| 9 | 13.8 | 5.686 | 568.6 | 23.79 |
| 10 | 13.8 | 4.604 | 460.4 | 19.26 |
| 11 | 13.8 | 4.293 | 429.3 | 17.96 |
| 12 | 13.8 | 3.521 | 352.1 | 14.73 |
| 13 | 13.8 | 4.725 | 472.5 | 19.77 |
| 14 | 13.8 | 3.300 | 330.0 | 13.80 |

**Why the IEC 60909 numbers differ, and why I did not force agreement.**
IEC 60909 is a standardised engineering method, not the classical Zbus
calculation:

- It multiplies the source voltage by c_max = 1.1.
- It ignores line charging and loads.
- It scales generator impedances by K_G = c_max / (1 + x''d sin φ), and
  network-transformer impedances by K_T.

I matched these one step at a time, and the gap shrinks as each one is
applied (13.43 % → 8.19 % → 4.41 %). What is left is mostly K_T and other IEC
details that gridsolve does not model.

### Protection (`python scripts/run_protection.py`)

**Educational example, not a protection study.** Relay locations and
settings are assumed (A5 in `assumptions.md`).

The design fault is a bolted fault at bus 14. R_down on line 9-14 is the
primary relay. R_up on line 7-9 is the backup, and its time dial is calculated
so it waits 0.3 s longer.

Each relay is given the current that flows through *its own branch* for this
fault, taken from the Zbus post-fault voltages: 7.935 kA and 5.291 kA, out of
13.805 kA total at the bus. Both pickups are at least 1.5 times the
base-case load current in their branch.

| Relay | Load current (kA) | Fault current seen (kA) | Pickup (kA, assumed) | TD | Trip time (s) |
|---|---:|---:|---:|---:|---:|
| R_down (line 9-14 at bus 9) | 0.400 | 7.935 | 0.6 | 1.000 (assumed) | 0.604 |
| R_up (line 7-9 at bus 7) | 1.130 | 5.291 | 1.7 | 0.329 (calculated) | 0.904 |

The margin is 0.300 s at the design fault and never smaller for weaker faults
(right panel). The relays see different currents, so the two curves at the
same x-value are *not* the comparison that matters. The dots are.

![Time-current curves and coordination margin](docs/img/tcc.png)

Curve constants (A, B, p): moderately inverse 0.0515, 0.1140, 0.02; very
inverse 19.61, 0.491, 2.0; extremely inverse 28.2, 0.1217, 2.0. I took them
from published tables that cite IEEE C37.112, because I could not read the
paywalled standard itself:

- [SEL technical paper, Table I](https://selinc.com/api/download/102555/);
- [Schneider Electric ADVC Operations Manual, Appendix E](https://www.productinfo.schneider-electric.com/advc-operationsmanual/pkr39809_advc_operations-manual/English/BM_ADVC3%20Operations%20Manual_0000999204.xml/$/TPC_ADVC3_OM_AppendixEIEEEInverseTimeProtectionTablesCPT_0001060656).

## Assumptions

The IEEE 14-bus data has no voltage levels, branch ratings or generator
reactances. Every value I had to supply is listed, with reasons, in
[`assumptions.md`](assumptions.md):

- **A1, A2:** 138 kV for buses 1 to 5; 13.8 kV for buses 6 to 14. These are
  used only to convert per-unit current to kA.
- **A3:** branch ratings of 200 MVA (lines between buses 1 to 5), 100 MVA
  (tapped transformers) and 50 MVA (all others).
- **A4:** X''d = 0.25 pu on 100 MVA for all five machines.
- **A5:** relay locations, pickups (0.6 and 1.7 kA), downstream time dial 1.0,
  margin 0.3 s.
- **A6:** pre-fault voltage 1.0 pu with loads neglected (options exist for
  both).

## Limitations

- **Not validated against real equipment or a real utility network.** The
  only network is the public IEEE 14-bus test case. All checks are against
  hand calculations, one textbook example and pandapower.
- **The textbook example was entered from memory.** I have not checked
  Saadat Example 6.7 against a printed copy. It is verified for internal
  consistency instead: the published voltages reproduce the given loads
  exactly (`test_published_answer_is_consistent_with_the_data`).
- **Generator Q limits are not enforced.** For example, the slack machine
  absorbs 16.55 Mvar against a listed range of 0 to 10 Mvar. PV-to-PQ
  switching is a Stretch goal.
- **One slack bus, dense matrices.** Fine for 14 buses, but slow for large
  networks (no sparse solver).
- **Short-circuit covers balanced three-phase faults only.** It uses assumed
  reactances and voltage levels, so the kA values are illustrative. It is not
  IEC 60909 or ANSI/IEEE C37 compliant.
- **The protection example is illustrative only.** It has no CTs, no
  instantaneous elements, no breaker time and no directional elements (which a
  meshed network needs). The curve constants come from secondary sources, not
  the standard text.
- **The data licence is informal.** MATPOWER states its case files are not
  under its BSD licence. The IEEE 14-bus case is widely used public test
  data. See [`data/README.md`](data/README.md).

## Repository layout

```text
gridsolve/      solver package (numpy, matplotlib, networkx only)
tests/          pytest suite
validation/     pandapower cross-checks (dev only)
scripts/        data download and result-generating scripts
data/           IEEE 14-bus CSVs, assumption CSVs, small test cases
results/        generated result tables (do not edit by hand)
docs/           figures and interview-prep notes
notebooks/      (reserved for exploratory notebooks)
```

## Environment

Developed and tested on Ubuntu 24.04.5 LTS (Linux 6.18) with Python 3.13.18.
CI runs on GitHub Actions `ubuntu-latest` with Python 3.12 and 3.13. Pinned
versions: numpy 2.4.6, matplotlib 3.11.2, networkx 3.7, pytest 9.2.0,
pandapower 3.5.6, pandas 2.3.3, scipy 1.18.1 (see `requirements*.txt`).

## References

- J. J. Grainger and W. D. Stevenson, *Power System Analysis*, McGraw-Hill, 1994.
- J. D. Glover, T. J. Overbye and M. S. Sarma, *Power System Analysis and Design*, Cengage.
- H. Saadat, *Power System Analysis*, 2nd ed., McGraw-Hill, 2002 (Example 6.7, used for the 3-bus test).
- IEEE Std C37.112, *IEEE Standard Inverse-Time Characteristics Equations for Overcurrent Relays*.
- IEC 60909-0, *Short-circuit currents in three-phase a.c. systems*. Used only through pandapower's implementation.
- R. D. Zimmerman, C. E. Murillo-Sánchez and R. J. Thomas, MATPOWER (source of the IEEE 14-bus file). University of Washington Power Systems Test Case Archive.
- L. Thurner et al., "pandapower: An Open-Source Python Tool for Convenient Modeling, Analysis, and Optimization of Electric Power Systems," *IEEE Trans. Power Systems*, 2018.

## License

MIT. See [LICENSE](LICENSE).
