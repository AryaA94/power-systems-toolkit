# Three-bus textbook example

Network data from Hadi Saadat, *Power System Analysis* (McGraw-Hill, 2nd ed.,
2002), Example 6.7 (Gauss-Seidel load flow). Line impedances are per unit on a
100 MVA base. Bus 1 is the slack at 1.05 pu. Bus 2 draws 256.6 MW + j110.2
Mvar and bus 3 draws 138.6 MW + j45.2 Mvar.

The published solution is V2 = 0.98 - j0.06 pu and V3 = 1.00 - j0.05 pu.

**How it was checked.** I entered these numbers from memory of the textbook
and have not compared them against a printed copy in this repository. They are
checked for internal consistency instead: `tests/test_loadflow.py` puts the
published voltages into Ybus and recovers the given loads *exactly* (to
floating-point precision). That would not happen if any impedance, load or
voltage had been misremembered. Arya: please confirm the example and page
number against a library copy before citing it in an interview.

This data is a few numbers from a worked example, used for verification and
credited to its source.
