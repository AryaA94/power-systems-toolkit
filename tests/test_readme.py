"""The README's numbers must be exactly what the code produces today.

If a change to the solver or data moves any reported figure, this test fails
until the README (and results/) are regenerated and updated.
"""

import pytest

from gridsolve.io import load_case
from gridsolve.loadflow import run_loadflow
from gridsolve.results import branch_table, bus_table, bus_table_md, total_losses
from gridsolve.shortcircuit import faults_table_md, three_phase_faults

from .conftest import CASE14, ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def net():
    return load_case(CASE14)


def test_bus_table_in_readme(net):
    assert bus_table_md(run_loadflow(net)) in README


def test_losses_and_iterations_in_readme(net):
    res = run_loadflow(net)
    p_loss, q_loss = total_losses(res)
    p_gen = sum(r.p_gen_mw for r in bus_table(res))
    assert f"Total generation {p_gen:.3f} MW, total load 259.000 MW, total branch losses" in README
    assert f"**{p_loss:.3f} MW** and {q_loss:.3f} Mvar" in README
    assert f"in **{res.iterations} iterations**" in README
    worst = max((r for r in branch_table(res)), key=lambda r: r.loading_pct)
    assert f"branch {worst.from_bus}-{worst.to_bus} at {worst.loading_pct:.1f} %" in README


def test_fault_table_in_readme(net):
    kv = {b.bus_id: b.base_kv for b in net.buses}
    assert faults_table_md(three_phase_faults(net), kv) in README


def test_pandapower_numbers_in_readme(net):
    pytest.importorskip("pandapower")
    from validation.compare_pandapower import compare_loadflow
    from validation.compare_shortcircuit import compare_shortcircuit

    c = compare_loadflow(net)
    # Round-off-level differences vary in their last digits between machines, so the
    # README states bounds, and the test checks the bounds hold here.
    assert "Max \\|V\\| difference below 1e-14 pu, max angle difference below 1e-12 deg" in README
    assert c["max_dvm_pu"] < 1e-14 and c["max_dva_deg"] < 1e-12
    s = compare_shortcircuit(net)
    assert f"Max difference {100 * s['max_rel_diff_classical']:.2f} % as computed" in README
    assert f"{100 * s['max_rel_diff_matched']:.2f} % after matching c = 1.1" in README
    assert f"{100 * s['max_rel_diff_kg']:.2f} % after also applying" in README


def test_protection_rows_in_readme():
    text = (ROOT / "results" / "protection.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| R_")]
    assert len(rows) == 2 and all(r in README for r in rows)


def test_results_files_are_up_to_date(net):
    # results/loadflow.md and shortcircuit.md must hold the current tables too.
    lf = (ROOT / "results" / "loadflow.md").read_text(encoding="utf-8")
    sc = (ROOT / "results" / "shortcircuit.md").read_text(encoding="utf-8")
    assert bus_table_md(run_loadflow(net)) in lf
    kv = {b.bus_id: b.base_kv for b in net.buses}
    assert faults_table_md(three_phase_faults(net), kv) in sc
