import pytest

from gridsolve.io import NetworkValidationError, find_islands, load_case
from gridsolve.model import BusType

from .conftest import CASE14

BUS_HDR = "bus_id,name,type"
BR_HDR = "from_bus,to_bus,r_pu,x_pu,b_pu"
GEN_HDR = "bus_id,p_mw,vset_pu"


# ---------------------------------------------------------------- IEEE 14 bus
def test_case14_counts():
    net = load_case(CASE14)
    assert net.base_mva == 100
    assert net.n_bus == 14
    assert len(net.branches) == 20
    assert len(net.generators) == 5
    assert len(net.loads) == 11


def test_case14_bus_types_and_totals():
    net = load_case(CASE14)
    types = [b.bus_type for b in net.buses]
    assert types.count(BusType.SLACK) == 1 and net.buses[0].bus_type is BusType.SLACK
    assert types.count(BusType.PV) == 4
    # Total load in the source file: 259.0 MW, 73.5 Mvar
    assert sum(ld.p_mw for ld in net.loads) == pytest.approx(259.0)
    assert sum(ld.q_mvar for ld in net.loads) == pytest.approx(73.5)


def test_case14_transformers_and_shunt():
    net = load_case(CASE14)
    taps = {(b.from_bus, b.to_bus): b.tap for b in net.branches if b.is_transformer}
    assert taps == {(4, 7): 0.978, (4, 9): 0.969, (5, 6): 0.932}
    assert net.bus(9).bs_mvar == 19


def test_case14_assumptions_are_applied_only_on_request():
    raw = load_case(CASE14, assumptions=False)
    assert all(b.base_kv == 0 for b in raw.buses)
    assert all(br.rate_mva == 0 for br in raw.branches)
    assert all(g.xdpp_pu is None for g in raw.generators)

    net = load_case(CASE14)
    assert net.bus(1).base_kv == 138 and net.bus(14).base_kv == 13.8
    assert all(br.rate_mva > 0 for br in net.branches)
    assert all(g.xdpp_pu == 0.25 for g in net.generators)


# ---------------------------------------------------------------- validation
def _problems(case_writer, **kw):
    with pytest.raises(NetworkValidationError) as err:
        load_case(case_writer(**kw))
    return " | ".join(err.value.problems)


GOOD_BUS = f"{BUS_HDR}\n1,a,slack\n2,b,pq\n3,c,pq"
GOOD_BR = f"{BR_HDR}\n1,2,0.01,0.1,0\n2,3,0.01,0.1,0"
GOOD_GEN = f"{GEN_HDR}\n1,0,1.0"


def test_valid_small_case_loads(case_writer):
    net = load_case(case_writer(bus=GOOD_BUS, branch=GOOD_BR, gen=GOOD_GEN))
    assert net.bus_ids == [1, 2, 3]


def test_duplicate_bus(case_writer):
    msg = _problems(case_writer, bus=GOOD_BUS + "\n2,dup,pq", branch=GOOD_BR, gen=GOOD_GEN)
    assert "duplicate bus id 2" in msg


def test_missing_slack(case_writer):
    bus = f"{BUS_HDR}\n1,a,pq\n2,b,pq\n3,c,pq"
    assert "no slack bus" in _problems(case_writer, bus=bus, branch=GOOD_BR, gen=GOOD_GEN)


def test_two_slacks(case_writer):
    bus = f"{BUS_HDR}\n1,a,slack\n2,b,slack\n3,c,pq"
    gen = f"{GEN_HDR}\n1,0,1\n2,0,1"
    assert "more than one slack" in _problems(case_writer, bus=bus, branch=GOOD_BR, gen=gen)


def test_island_detected(case_writer):
    bus = GOOD_BUS + "\n4,d,pq\n5,e,pq"
    branch = GOOD_BR + "\n4,5,0.01,0.1,0"
    msg = _problems(case_writer, bus=bus, branch=branch, gen=GOOD_GEN)
    assert "2 islands" in msg and "[4, 5]" in msg


def test_out_of_service_branch_can_create_island(case_writer):
    branch = "from_bus,to_bus,r_pu,x_pu,b_pu,in_service\n1,2,0.01,0.1,0,1\n2,3,0.01,0.1,0,0"
    assert "islands" in _problems(case_writer, bus=GOOD_BUS, branch=branch, gen=GOOD_GEN)


def test_unknown_bus_in_branch_and_load(case_writer):
    branch = GOOD_BR + "\n3,9,0.01,0.1,0"
    msg = _problems(case_writer, bus=GOOD_BUS, branch=branch, gen=GOOD_GEN, load="bus_id,p_mw,q_mvar\n7,1,1")
    assert "branch 3-9 refers to unknown bus 9" in msg
    assert "load refers to unknown bus 7" in msg


def test_pv_bus_without_generator(case_writer):
    bus = f"{BUS_HDR}\n1,a,slack\n2,b,pv\n3,c,pq"
    assert "bus 2 is pv but has no in-service generator" in _problems(
        case_writer, bus=bus, branch=GOOD_BR, gen=GOOD_GEN
    )


def test_zero_impedance_branch(case_writer):
    branch = f"{BR_HDR}\n1,2,0,0,0\n2,3,0.01,0.1,0"
    assert "zero impedance" in _problems(case_writer, bus=GOOD_BUS, branch=branch, gen=GOOD_GEN)


def test_unknown_bus_type(case_writer):
    bus = f"{BUS_HDR}\n1,a,slack\n2,b,load\n3,c,pq"
    assert "unknown type 'load'" in _problems(case_writer, bus=bus, branch=GOOD_BR, gen=GOOD_GEN)


def test_all_problems_reported_together(case_writer):
    bus = f"{BUS_HDR}\n1,a,pq\n1,b,pq\n3,c,pq"
    msg = _problems(case_writer, bus=bus, branch=GOOD_BR, gen=GOOD_GEN)
    assert "duplicate bus id 1" in msg and "no slack bus" in msg


def test_find_islands_case14_is_one_island():
    assert find_islands(load_case(CASE14)) == [set(range(1, 15))]
