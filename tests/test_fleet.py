from random import Random

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from dispatch_engine.fleet import free_loading, plan, receive
from dispatch_engine.fleet_api import FleetConfig

CONFIG = FleetConfig(bays=1, vans=2).model_dump()
CARE = {"Authorization": "Bearer care"}
D1 = {"Authorization": "Bearer d1"}
D2 = {"Authorization": "Bearer d2"}


def order(ref, crates=12, age=0, lat=51.960, lon=7.630):
    return dict(ref=ref, crates=crates, age_seconds=age, lat=lat, lon=lon)


def assert_schedule(result, rows, config, reserved=()):
    by_ref = {o["ref"]: o for o in rows}
    bays = [[] for _ in range(config["bays"])]
    vans = [[] for _ in range(config["vans"])]
    for trip in [*reserved, *result["routes"]]:
        bays[trip["bay"]].append((trip["load_start"], trip["depart"]))
        vans[trip["van"]].append((trip["load_start"], trip["return_at"]))
    for resource in bays + vans:
        resource.sort()
        assert all(a[1] <= b[0] for a, b in zip(resource, resource[1:]))
    seen = set()
    for trip in result["routes"]:
        assert sum(by_ref[s["ref"]]["crates"] for s in trip["stops"]) <= 20
        assert trip["return_at"] <= config["shift_end"]
        for stop in trip["stops"]:
            ref = stop["ref"]
            assert ref not in seen
            seen.add(ref)
            assert by_ref[ref]["pick"]["end"] <= trip["load_start"]
            assert stop["completion"] <= by_ref[ref]["due"]
    assert seen.isdisjoint(result["unassigned"])


def test_loading_gaps_and_vehicle_occupancy():
    assert free_loading(0, 10, 20, [[(10, 20)]], [(30, 50)]) == (0, 0)
    assert free_loading(1, 10, 20, [[(10, 20)]], [(30, 50)]) == (50, 0)
    assert free_loading(0, 10, 20, [[(0, 50)], []], []) == (0, 1)


def test_two_vans_share_one_bay_and_reuse_after_return():
    rows, _ = receive([], 100, 0, CONFIG, [order("A"), order("B")])
    result = plan(rows, 0, CONFIG, [])
    assert result["planned_orders"] == 2 and len(result["routes"]) == 2
    assert_schedule(result, rows, CONFIG)
    reserved = result["routes"]
    rows2, _ = receive([], 100, 0, CONFIG, [order("C")])
    next_plan = plan(rows2, 0, CONFIG, reserved)
    assert next_plan["planned_orders"] == 1
    assert_schedule(next_plan, rows2, CONFIG, reserved)


def test_deadline_stock_and_shift_rejections():
    rows, stock = receive([], 5, 0, CONFIG, [order("A", 6), order("B", 2, 7199)])
    assert stock == 5
    assert all(o["decision"] == "rejected" for o in rows)
    rows, _ = receive([], 100, 0, CONFIG, [order("C", 10)])
    short = dict(CONFIG, shift_end=600)
    result = plan(rows, 0, short, [])
    assert result["planned_orders"] == 0 and result["unassigned"] == ["C"]


def test_random_fleet_constraints():
    rng = Random(21)
    for _ in range(25):
        incoming = [
            order(
                str(i),
                rng.randint(1, 9),
                rng.randint(0, 6500),
                51.96 + rng.uniform(-0.02, 0.02),
                7.63 + rng.uniform(-0.03, 0.03),
            )
            for i in range(12)
        ]
        rows, _ = receive([], 120, 0, CONFIG, incoming)
        for policy in ("insertion", "sequential"):
            result = plan(rows, 0, CONFIG, [], policy)
            assert_schedule(result, rows, CONFIG)
            assert result["planned_orders"] + len(result["unassigned"]) == sum(
                o["decision"] == "accepted" for o in rows
            )


@pytest.fixture
def client(tmp_path, monkeypatch):
    from dispatch_engine import api, delivery, fleet_api, operations, storage, warehouse_api

    monkeypatch.setenv(
        "DELIVERY_TOKENS_JSON",
        '{"care":{"role":"care","actor_id":"ops"},"d1":{"role":"driver","actor_id":"driver-1"},'
        '"d2":{"role":"driver","actor_id":"driver-2"}}',
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'fleet.db'}")
    storage.Base.metadata.create_all(engine)
    for module in (api, delivery, fleet_api, operations, warehouse_api):
        monkeypatch.setattr(module, "Session", sessionmaker(engine, expire_on_commit=False))
    with TestClient(api.app) as c:
        yield c
    engine.dispose()


def test_publish_release_and_driver_isolation(client):
    assert client.get("/fleet").status_code == 200
    assert client.post("/v1/fleets", headers=D1, json={}).status_code == 403
    b = client.post("/v1/fleets", headers=CARE, json=dict(vans=2, bays=1)).json()
    path = "/v1/fleets/" + b["id"]

    def post(endpoint, **body):
        nonlocal b
        response = client.post(
            path + endpoint, headers=CARE, json=dict(version=b["version"], **body)
        )
        assert response.status_code == 200, response.text
        b = response.json()

    post("/intake", orders=[order("A"), order("B")])
    preview = client.post(path + "/preview", headers=CARE, json=dict(version=b["version"])).json()
    assert len(preview["routes"]) == 2
    assert client.get(path, headers=CARE).json() == b
    post("/publish")
    assert len(b["trips"]) == 2
    assert client.post(path + "/publish", headers=CARE, json=dict(version=1)).status_code == 409
    assert (
        client.post(path + "/release", headers=CARE, json=dict(version=b["version"])).status_code
        == 409
    )
    for _ in range(2):
        post("/advance", seconds=86400)
        post("/release")
    assert all(t["status"] == "released" for t in b["trips"])
    waves = [t["wave_id"] for t in b["trips"]]
    for wave, mine, other in zip(waves, (D1, D2), (D2, D1)):
        path_wave = "/v1/waves/" + wave
        assert client.get(path_wave, headers=mine).status_code == 200
        assert client.get(path_wave, headers=other).status_code == 404
        assert len(client.get(path_wave, headers=CARE).json()["stops"]) == 1


def test_pending_limit_and_duplicate_refs(client):
    b = client.post("/v1/fleets", headers=CARE, json={}).json()
    path = "/v1/fleets/" + b["id"]
    response = client.post(
        path + "/intake", headers=CARE, json=dict(version=1, orders=[order("A"), order("A")])
    )
    assert response.status_code == 409
    assert client.get(path, headers=CARE).json()["version"] == 1


def test_adaptive_keeps_the_better_feasible_candidate():
    rng = Random(77)
    for _ in range(12):
        incoming = [
            order(
                str(i),
                rng.randint(2, 8),
                rng.randint(0, 6200),
                51.96 + rng.uniform(-0.02, 0.02),
                7.63 + rng.uniform(-0.03, 0.03),
            )
            for i in range(14)
        ]
        rows, _ = receive([], 120, 0, CONFIG, incoming)
        baseline = plan(rows, 0, CONFIG, [], "sequential")
        adaptive = plan(rows, 0, CONFIG, [], "adaptive")
        assert adaptive["planned_orders"] >= baseline["planned_orders"]
        if adaptive["planned_orders"] == baseline["planned_orders"]:
            assert adaptive["distance_m"] <= baseline["distance_m"]
        assert_schedule(adaptive, rows, CONFIG)


def test_breakdown_preview_apply_and_replay(client):
    board = client.post("/v1/fleets", headers=CARE, json=dict(vans=2)).json()
    path = "/v1/fleets/" + board["id"]
    for endpoint, body in [("intake", dict(orders=[order("A")])), ("publish", {})]:
        board = client.post(
            path + "/" + endpoint, headers=CARE, json=dict(version=board["version"], **body)
        ).json()
    body = dict(version=board["version"], kind="breakdown", van=1, minutes=180)
    url = path + "/incident"
    assert client.post(url, headers=D1, json=body).status_code == 403
    result = client.post(url, headers=CARE, json=body).json()
    assert result["baseline"] == 0 and result["planned"] == 1 and result["reassigned"] == ["A"]
    assert client.get(path, headers=CARE).json() == board
    body["apply"] = True
    updated = client.post(url, headers=CARE, json=body).json()
    assert updated["trips"][0]["van"] == 1
    assert updated["orders"][0]["due"] == board["orders"][0]["due"]
    assert board["available"] == updated["available"]
    assert client.post(url, headers=CARE, json=body).status_code == 409
    assert updated["config"]["incidents"][0]["previous"] == board["trips"]


def test_disruption_preserves_started_load_and_blocks_reuse():
    from dispatch_engine.fleet import recover

    rows, _ = receive([], 100, 0, CONFIG, [order("A"), order("B")])
    trips = plan(rows, 0, CONFIG, [])["routes"]
    for i, t in enumerate(trips):
        t.update(id=str(i), status="planned")
        rows[i]["trip_id"] = str(i)
    clock = trips[0]["load_start"]
    report, config, fixed = recover(rows, trips, clock, CONFIG, "breakdown", 1, 180, 15)
    assert fixed == [trips[0]]
    assert all(t["van"] == 0 and t["load_start"] >= fixed[0]["return_at"] for t in report["routes"])
    extra, _ = receive([], 100, clock, config, [order("C")])
    assert all(t["van"] != 1 for t in plan(extra, clock, config, fixed)["routes"])
    with pytest.raises(ValueError):
        recover(rows, trips, clock, CONFIG, "breakdown", 0, 180, 15)


def test_traffic_infeasible_and_no_stock_loss(client):
    b = client.post("/v1/fleets", headers=CARE, json={}).json()
    path = "/v1/fleets/" + b["id"]
    for endpoint, body in [
        ("intake", dict(orders=[order("A", 1, 5400, 52.0)])),
        ("publish", {}),
        ("incident", dict(kind="traffic", speed_kmh=5, apply=True)),
    ]:
        r = client.post(
            path + "/" + endpoint, headers=CARE, json=dict(version=b["version"], **body)
        )
        assert r.status_code == 200, r.text
        b = r.json()
    assert not b["trips"] and b["available"] == 119
    assert b["config"]["incidents"][0]["report"]["unassigned"] == ["A"]
    assert b["orders"][0]["trip_id"] is None
