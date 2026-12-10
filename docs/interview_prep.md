# Interview prep: explain and defend each milestone

Short answers in my own words. Every number quoted here comes from the scripts
named in the README; rerun them before an interview to be sure.

## M1: Per-unit and the data model

**Why per-unit?** Every quantity is divided by a base (S_base = 100 MVA;
V_base per voltage zone; Z_base = kV²/MVA). Values from 138 kV and 13.8 kV
parts of the network land on the same scale, near 1.0, so mistakes stand out.
With voltage bases chosen in the transformer's turns ratio, an ideal
transformer disappears from the circuit. Machine data from different
nameplates converts to one base with z_new = z_old (kV_old/kV_new)² (MVA_new/MVA_old).

**Slack, PV and PQ buses.**
- **PQ (load bus):** P and Q are known; |V| and θ are unknown.
- **PV (generator bus):** P and |V| are known (the governor and AVR hold them);
  Q and θ are unknown.
- **Slack:** |V| and θ are fixed, and θ = 0 is the angle reference. Its P and Q
  are unknown. Losses aren't known until the load flow is solved, so one machine
  has to pick up "whatever is left over".

**Why validate islands?** Each island needs its own angle reference and its
own power balance. A second island has no slack, so its equations are singular.

## M2: Ybus

- Each branch is a π model: series y = 1/(r + jx), and jB/2 at each end.
- Diagonal Y_ii is the sum of all admittances at bus i. Off-diagonal Y_ik is
  −y between i and k.
- An off-nominal tap t on the from side gives Y_ff = (y + jB/2)/t² and
  Y_ft = Y_tf = −y/t.
- A phase shift makes Y_ft ≠ Y_tf, so Ybus is no longer symmetric.
- **Why mostly zeros?** A bus only connects to a few neighbours. That sparsity
  is what makes large-network solvers fast (this project uses dense matrices,
  which is fine for 14 buses).

## M3: Newton-Raphson

- **Unknowns:** θ at every non-slack bus, and |V| at every PQ bus.
- **Mismatches:** ΔP at every non-slack bus, and ΔQ at PQ buses only (a PV
  bus's Q is an output, not a specification).
- **Jacobian blocks:** J1 = ∂P/∂θ, J2 = ∂P/∂|V|, J3 = ∂Q/∂θ, J4 = ∂Q/∂|V|.
- **NR vs Gauss-Seidel:**
  - NR uses the full set of derivatives and converges *quadratically*: correct
    digits roughly double each iteration (here 7e-4 → 6e-8 → 5e-15).
  - Gauss-Seidel updates one bus at a time with no derivative information, and
    converges linearly. It often needs tens to hundreds of iterations, more as
    the system grows.
  - NR costs more per iteration (a linear solve), but needs far fewer of them.
- **How do I know my solver is right?**
  - It reproduces a textbook example exactly.
  - It matches pandapower (an independent, peer-reviewed tool) to round-off (below 1e-14 pu)
    on identical data.
  - The Jacobian matches finite differences.
  - Power balance closes: generation − load = losses.
- **The 1962 printed voltages** differ by up to 0.0013 pu. pandapower differs
  from them by the same amount, so the old printed values, not either solver,
  are inexact.

## M4: Results

- **Branch flows:** S_from = V_f·conj(Y_ff V_f + Y_ft V_t).
- **Loss** = S_from + S_to.
- **Q loss can be negative**, because line charging produces Mvar.
- **Why 9 buses read "high":** the case's own generator set points are 1.01 to
  1.09 pu. That is a property of the test case, not a solver error.
- **Why "assumed" on every loading figure:** the source data has no ratings.

## M5: Short-circuit

- **Why X''?** Just after a fault, the machine's flux can't change instantly,
  so it looks like a voltage behind its subtransient reactance. That gives the
  largest current, which is what breakers must interrupt and relays see first.
  Later the current decays toward the transient (X') and then the steady-state
  (Xd) value.
- **Zbus:** Z_kk is the Thevenin impedance at bus k, so I_f = V_pre / Z_kk.
  The off-diagonal Z_ik gives every bus's voltage dip: V_i = V_pre − Z_ik·I_f.
- **Why the IEC 60909 results differ:**
  - IEC uses c = 1.1, drops line charging and loads, and scales impedances by
    K_G and K_T.
  - Matching c and charging brings the gap from 13.43 % to 8.19 %; adding K_G
    brings it to 4.41 %. The rest is mainly K_T.
  - For breaker sizing a utility would use the standard (IEC 60909 or ANSI/IEEE
    C37), because it builds in deliberate conservatism.

## M6: Protection

- **The curve:** t = TD·(A/(M^p − 1) + B), with M = I/I_pickup. A larger TD
  scales the whole curve up, and nothing trips at M ≤ 1.
- **Coordination:** the backup (upstream) relay must wait at least the margin
  (0.3 s here) longer than the primary, for every fault the primary should
  clear. I solved for the upstream time dial at the maximum fault and checked
  that the margin only grows for weaker faults.
- **Why each relay gets its own current:** the grid is meshed. For a bus-14
  fault, line 9-14 carries 7.935 kA but line 7-9 only 5.291 kA, because bus 9
  is also fed from buses 4 and 10. A real meshed network would also need
  directional relays.
- **Pickup above load:** my first R_up pickup (1.0 kA) was below line 7-9's
  load current (1.130 kA), so it would have tripped on load. The script now
  enforces pickup ≥ 1.5 × load current.

## Likely follow-up questions

1. How would you add generator Q limits? *When a PV bus's Q goes outside its
   limits, fix Q at that limit, turn the bus into a PQ bus and resolve.*
2. What changes for an unsymmetrical fault? *Use sequence networks: a
   single-line-to-ground fault puts the positive, negative and zero sequence
   networks in series. It needs zero-sequence data the IEEE 14-bus case
   doesn't have.*
3. What would you do differently for a 10,000-bus network? *Use sparse Ybus
   and Jacobian with a sparse LU solver, a better starting point, and possibly
   fast-decoupled load flow.*
