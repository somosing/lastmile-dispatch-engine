import io
import json
from dataclasses import replace
from unittest.mock import patch
import pytest
from dispatch_engine.domain import Problem,Order,Vehicle,matrices
from dispatch_engine.routing import road_matrix, RoutingError
from dispatch_engine.solver import greedy,optimize


def scenario():
    return Problem((50.94,6.96),(Order('a',50.941,6.96,1000,1,service=0),Order('b',50.942,6.96,1000,1,service=0)),(Vehicle('v',10000,10),))


def fake_response(durations=None):
    return io.BytesIO(json.dumps({'code':'Ok','distances':[[0,10,30],[11,0,20],[21,40,0]],'durations':durations or [[0,2.1,5],[2,0,4],[4,7,0]]}).encode())


def test_directed_matrix_and_rounding():
    with patch('dispatch_engine.routing.urlopen',return_value=fake_response()) as fetch:
        p=road_matrix(scenario(),base_url='http://localhost:5000')
    assert '6.960000,50.940000' in fetch.call_args.args[0]
    d,t=matrices(p)
    assert d[0][1]==10 and d[1][0]==11 and t[0][1]==3
    assert matrices(p) is matrices(p)


@pytest.mark.parametrize('solve',[greedy,optimize])
def test_solver_uses_directed_road_matrix(solve):
    with patch('dispatch_engine.routing.urlopen',return_value=fake_response()):
        p=road_matrix(scenario())
    r=solve(p)
    assert r.distance_m==51
    assert not r.dropped and r.sla_ratio==1
    assert [s.order_id for s in r.routes[0].stops]==['a','b']


@pytest.mark.parametrize('durations',[[[0,2,None],[2,0,4],[4,7,0]],[[0,2],[2,0]],[[0,2,-1],[2,0,4],[4,7,0]]])
def test_invalid_matrix_is_rejected(durations):
    with patch('dispatch_engine.routing.urlopen',return_value=fake_response(durations)),pytest.raises(RoutingError):
        road_matrix(scenario())


def test_unavailable_osrm_no_fallback():
    with patch('dispatch_engine.routing.urlopen',side_effect=TimeoutError),pytest.raises(RoutingError):
        road_matrix(scenario())


def test_approximate_matrix_cached_per_problem():
    p=scenario();assert matrices(p) is matrices(p)
    assert matrices(replace(p))==matrices(p)
