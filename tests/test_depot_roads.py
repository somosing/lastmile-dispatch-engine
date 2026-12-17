import io
import json
from unittest.mock import patch

import pytest

from dispatch_engine import routing
from dispatch_engine.retry import STOPS
from dispatch_engine.warehouse import DEPOT


def reply(data):
    return io.BytesIO(json.dumps(data).encode())


def test_road_legs_are_directed_and_rounded():
    points = [DEPOT, STOPS[0]]
    data = dict(
        code="Ok",
        sources=[{"distance": 0}] * 2,
        destinations=[{"distance": 0}] * 2,
        distances=[[0, 10.1], [12, 0]],
        durations=[[0, 2.1], [4, 0]],
    )
    with patch.object(routing, "urlopen", return_value=reply(data)) as fetch:
        legs = routing.road_legs(points)
    assert legs[points[0], points[1]] == (11, 3)
    assert legs[points[1], points[0]] == (12, 4)
    assert "/table/v1/driving/" in fetch.call_args.args[0]


@pytest.mark.parametrize(
    "data",
    [
        dict(code="NoTable"),
        dict(code="Ok", distances=[[0, None], [2, 0]], durations=[[0, 1], [1, 0]]),
        dict(code="Ok", distances=[[0]], durations=[[0]]),
    ],
)
def test_bad_road_matrix_fails(data):
    with (
        patch.object(routing, "urlopen", return_value=reply(data)),
        pytest.raises(routing.RoutingError),
    ):
        routing.road_legs([DEPOT, STOPS[0]])


def test_geometry_and_no_fallback(monkeypatch):
    monkeypatch.setenv("DEPOT_ROUTING", "osrm")
    data = dict(code="Ok", routes=[dict(geometry=dict(coordinates=[[7.63, 51.96], [7.64, 51.97]]))])
    with patch.object(routing, "urlopen", return_value=reply(data)):
        assert routing.road_geometry([DEPOT, STOPS[0]]) == [(51.96, 7.63), (51.97, 7.64)]
    with (
        patch.object(routing, "urlopen", side_effect=TimeoutError),
        pytest.raises(routing.RoutingError),
    ):
        routing.depot_config()


def test_traffic_factor_scales_time_only(monkeypatch):
    monkeypatch.setenv("DEPOT_ROUTING", "osrm")
    n = 6
    matrix = [[0 if i == j else 10 for j in range(n)] for i in range(n)]
    data = dict(
        code="Ok",
        sources=[{"distance": 0}] * 6,
        destinations=[{"distance": 0}] * 6,
        distances=matrix,
        durations=matrix,
    )
    with patch.object(routing, "urlopen", return_value=reply(data)):
        result = routing.depot_config(1.5)["leg_matrix"]
    assert result[DEPOT, STOPS[0]] == (10, 15)
    with pytest.raises(routing.RoutingError):
        routing.depot_config(4)


@pytest.mark.parametrize("distance", [201, -1, None, True])
def test_bad_snap(distance):
    points = [DEPOT, STOPS[0]]
    matrix = [[0, 10], [12, 0]]
    data = dict(
        code="Ok",
        distances=matrix,
        durations=matrix,
        sources=[dict(distance=distance)] * 2,
        destinations=[dict(distance=0)] * 2,
    )
    with (
        patch.object(routing, "urlopen", return_value=reply(data)),
        pytest.raises(routing.RoutingError),
    ):
        routing.road_legs(points)


def test_direct_trip_uses_directed_road_time():
    from dispatch_engine.fleet import receive

    config = dict(
        pickers=1,
        pick_setup=1,
        pick_rate=1,
        load_setup=1,
        load_rate=1,
        leg_matrix={(DEPOT, STOPS[0]): (10, 7200)},
    )
    item = dict(lat=STOPS[0][0], lon=STOPS[0][1], crates=1, age_seconds=0)
    rows, stock = receive([], 10, 0, config, [item])
    assert stock == 10 and rows[0]["decision"] == "rejected"
