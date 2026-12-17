from uuid import uuid4
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from dispatch_engine.day import replay


@pytest.fixture
def call(tmp_path, monkeypatch):
    from dispatch_engine import api, depot, tracking

    engine = create_engine(f"sqlite:///{tmp_path / 'roles.db'}")
    depot.Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(depot, "Session", sessions)
    monkeypatch.setattr(tracking, "Session", sessions)
    keys = depot.provision()
    keys["outside"] = depot.provision()["dispatch-1"]
    with TestClient(api.app) as client:

        def request(name, path="", body=None, status=200):
            r = client.request(
                "POST" if body is not None else "GET",
                "/v1/depot" + path,
                headers={"Authorization": "Bearer " + keys.get(name, "invalid")},
                json=body,
            )
            assert r.status_code == status, r.text
            return r.json() if r.content else None

        def remove(name):
            r = client.delete(
                "/v1/depot/location", headers={"Authorization": "Bearer " + keys[name]}
            )
            assert r.status_code == 204, r.text

        request.remove = remove
        request.sessions = sessions
        request.keys = keys
        yield request
    engine.dispose()


def test_visibility_and_reservations(call):
    b = dict(key=str(uuid4()), stop=1, crates=5)
    call("unknown", status=401)
    for _ in range(2):
        call("customer-1", "/orders", b)
    call("customer-1", "/orders", dict(b, stop=2), 409)
    for name in ["customer-2", "driver-1", "outside"]:
        assert not call(name)["orders"]
    assert call("warehouse-1")["stock"] == 175
    call("customer-2", "/orders/MS-1001", dict(version=1, action="cancel"), 404)
    call("customer-1", "/orders/MS-1001", dict(version=1, action="cancel"))
    assert call("warehouse-1")["stock"] == 180


def test_driver_isolation_and_care(call):
    for i in range(1, 4):
        call(f"customer-{i}", "/orders", dict(key=str(uuid4()), stop=i, crates=12))
        for v, act in enumerate(["pick", "pack"], 1):
            call("warehouse-1", f"/orders/MS-100{i}", dict(action=act, version=v))
    call("customer-1", "/dispatch", {}, 403)
    call("dispatch-1", "/dispatch", {})
    drivers = [call(f"driver-{i}")["orders"] for i in range(1, 4)]
    assert all(len(d) == 1 for d in drivers)
    o = drivers[0][0]
    path = "/orders/" + o["ref"]
    call("driver-2", path, dict(action="deliver", version=4), 404)
    call("driver-1", path, dict(action="absent", version=4))
    call("care-1", path, dict(action="retry", version=4), 409)
    call("care-1", path, dict(action="retry", version=5))
    call("driver-1", path, dict(action="deliver", version=6))
    row = next(o for o in call("dispatch-1")["orders"] if o["state"] == "delivered")
    assert len(row["events"]) == 7


@pytest.mark.parametrize("vans", [1, 3, 6])
def test_shift(vans):
    r = replay(vans=vans)
    assert r == replay(vans=vans)
    assert 0 <= r["utilization_pct"] <= 100
    assert r["received"] == r["scheduled"] + r["rejected"] + r["unassigned"]
    assert sum(h["completed"] for h in r["hourly"]) == r["scheduled"]
    assert sum(h["received"] for h in r["hourly"]) == r["received"]


def test_rotation(call):
    from dispatch_engine.demo_depot import rotate

    call("customer-1", "/orders", dict(key=str(uuid4()), stop=1, crates=5))
    with pytest.raises(ValueError):
        rotate(call.keys["driver-1"])
    keys = rotate(call.keys["dispatch-1"])
    assert len(keys) == 10
    for name in keys:
        call(name, status=401)
    call("outside")
    call.keys.update(keys)
    assert call("customer-1")["orders"][0]["crates"] == 5


def missed(call):
    path = "/orders/MS-1001"
    call("customer-1", "/orders", dict(key=str(uuid4()), stop=1, crates=5))
    for version, action in enumerate(["pick", "pack"], 1):
        call("warehouse-1", path, dict(version=version, action=action))
    initial = call("dispatch-1", "/dispatch", {})["orders"][0]
    call("driver-1", path, dict(action="absent", version=4))
    return path, initial


def test_impossible_retry_and_physical_return(call, monkeypatch):
    from dispatch_engine import depot
    from datetime import datetime, timedelta

    path, o = missed(call)
    monkeypatch.setattr(
        depot, "now", lambda: datetime.fromisoformat(o["due"]) - timedelta(minutes=10)
    )
    call("care-1", path, dict(version=5, action="later"), 409)
    call("care-1", path, dict(version=5, action="return"))
    assert call("warehouse-1")["stock"] == 175
    call("driver-1", path, dict(version=6, action="restock"), 403)
    call("warehouse-1", path, dict(version=6, action="restock"))
    call("warehouse-1", path, dict(version=6, action="restock"), 409)
    assert call("warehouse-1")["stock"] == 180


def test_retry_window(call):
    path, o = missed(call)
    call("care-1", path, dict(action="later", version=5))
    job = call("customer-1")["orders"][0]
    assert job["initial_eta"] == o["eta"] and job["due"] == o["due"]
    assert job["eta"] >= job["ready_at"]
    call("driver-1", path, dict(action="deliver", version=6), 409)


def test_middle_insert_only():
    from dispatch_engine.retry import insert_retry, itinerary
    from datetime import datetime, timezone, timedelta

    now = datetime.now(timezone.utc)
    first, miss, last = [
        dict(stop=1, due=(now + timedelta(minutes=m)).isoformat()) for m in (5, 17, 40)
    ]
    # Last stop is far enough that returning to zone one would be late.
    last["stop"] = 4
    assert not itinerary([miss, first, last], miss, 1, now, 15)
    assert not itinerary([first, last, miss], miss, 1, now, 15)
    assert insert_retry([first, last], miss, 1, now, 15)[2][1][0] is miss


def test_bay_booking_carries_across_dispatch_calls(call):
    for i in range(1, 4):
        call(f"customer-{i}", "/orders", dict(key=str(uuid4()), stop=i, crates=12))
        for v, action in enumerate(["pick", "pack"], 1):
            call("warehouse-1", f"/orders/MS-100{i}", dict(action=action, version=v))
        rows = call("dispatch-1", "/dispatch", {})["orders"]
    assert rows[0]["bay"] != rows[1]["bay"]
    previous = next(o for o in rows[:2] if o["bay"] == rows[2]["bay"])
    assert rows[2]["load_start"] >= previous["depart"]
    assert "bay" not in call("customer-1")["orders"][0]


def test_overview_and_seed(call):
    from dispatch_engine import seed_depot

    seed_depot.seed(call.keys)
    result = call("dispatch-1", "/overview")
    assert len(result["stops"]) == 5
    assert len(result["drivers"]) == 3
    states = {o["state"] for o in result["board"]["orders"]}
    assert {"accepted", "picking", "packed", "absent", "delivered"} <= states
    call("customer-1", "/overview", status=403)
    call("driver-1", "/overview", status=403)
    call("outside", "/overview")


def test_location_is_scoped_and_removed_when_work_ends(call, monkeypatch):
    from dispatch_engine import tracking

    location = dict(lat=51.96, lon=7.63, accuracy=20)
    call("driver-1", "/location", location, 409)
    call("customer-1", "/location", location, 403)
    call("driver-1", "/location", dict(location, lat=91), 422)
    path, _ = missed(call)
    call("driver-1", "/location", location, 204)
    positions = call("dispatch-1", "/overview")["positions"]
    assert len(positions) == 1 and positions[0]["driver"] == "driver-1"
    assert not call("outside", "/overview")["positions"]
    call("customer-1", "/overview", status=403)
    call.remove("driver-1")
    assert not call("dispatch-1", "/overview")["positions"]
    call("driver-1", "/location", location, 204)
    call("care-1", path, dict(action="retry", version=5))
    call("driver-1", path, dict(action="deliver", version=6))
    assert not call("dispatch-1", "/overview")["positions"]


def test_location_staleness_and_retention(call, monkeypatch):
    from dispatch_engine import tracking
    from time import time

    missed(call)
    call("driver-1", "/location", dict(lat=51.96, lon=7.63, accuracy=20), 204)
    stamp = int(time())
    monkeypatch.setattr(tracking, "time", lambda: stamp + tracking.FRESH_SECONDS + 1)
    assert call("dispatch-1", "/overview")["positions"][0]["stale"]
    monkeypatch.setattr(tracking, "time", lambda: stamp + tracking.VISIBLE_SECONDS + 1)
    assert not call("dispatch-1", "/overview")["positions"]
    with call.sessions.begin() as s:
        tracking.purge(s, stamp + tracking.RETENTION_SECONDS + 1)
    with call.sessions() as s:
        assert not s.query(tracking.Position).all()


def test_forecast_permissions_and_input(call):
    call("customer-1", "/forecast-demo", status=403)
    result = call("dispatch-1", "/forecast-demo")
    assert len(result["hours"]) == 24
    call("dispatch-1", "/forecast", dict(history=[], hours=24, rate=4), 422)


def test_depot_uses_road_matrix_and_fails_closed(call, monkeypatch):
    from unittest.mock import patch
    from io import BytesIO
    import json
    from uuid import uuid4

    monkeypatch.setenv("DEPOT_ROUTING", "osrm")
    call("customer-1", "/orders", dict(key=str(uuid4()), stop=1, crates=5))
    for version, action in enumerate(["pick", "pack"], 1):
        call("warehouse-1", "/orders/MS-1001", dict(version=version, action=action))
    with patch("dispatch_engine.routing.urlopen", side_effect=TimeoutError):
        call("dispatch-1", "/dispatch", {}, 503)
    assert call("dispatch-1")["orders"][0]["state"] == "packed"
    matrix = [[0 if i == j else 60 for j in range(6)] for i in range(6)]

    def response(url, **kwargs):
        data = (
            dict(
                code="Ok",
                sources=[{"distance": 0}] * 6,
                destinations=[{"distance": 0}] * 6,
                distances=matrix,
                durations=matrix,
            )
            if "/table/" in url
            else dict(
                code="Ok",
                routes=[dict(geometry=dict(coordinates=[[7.63, 51.96], [7.636, 51.965]]))],
            )
        )
        return BytesIO(json.dumps(data).encode())

    with patch("dispatch_engine.routing.urlopen", side_effect=response):
        result = call("dispatch-1", "/dispatch", {})
        driver = result["orders"][0]["driver"]
        assert call("dispatch-1", "/overview")["routing_mode"] == "osrm"
        assert len(call("dispatch-1", f"/routes/{driver}/geometry")["points"]) == 2
        call("customer-1", f"/routes/{driver}/geometry", status=403)


def test_driver_replay(call):
    call("customer-1", "/orders", dict(key=str(uuid4()), stop=1, crates=2))
    path = "/orders/MS-1001"
    for version, action in enumerate(["pick", "pack"], 1):
        call("warehouse-1", path, dict(version=version, action=action))
    call("dispatch-1", "/dispatch", {})
    cmd = dict(action="deliver", version=4, command_id=str(uuid4()))
    first = call("driver-1", path, cmd)
    assert call("driver-1", path, cmd) == first
    assert "command_hash" not in str(first)
    assert len(first["orders"][0]["events"]) == 5
    call("driver-1", path, dict(cmd, action="absent"), 409)
    call("driver-2", path, cmd, 404)
