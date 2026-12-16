from random import Random

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from dispatch_engine.warehouse import admit, direct_seconds, earliest_slot, stage
from dispatch_engine.warehouse_api import Config

CONFIG = Config().model_dump()
CARE = {"Authorization": "Bearer care"}
DRIVER = {"Authorization": "Bearer driver"}


def order(ref, crates=2, age=0):
    return dict(ref=ref, crates=crates, lat=51.960, lon=7.630, age_seconds=age)


def assert_resources(orders):
    for key in ("pick", "load"):
        slots = {}
        for o in orders:
            if o["decision"] != "accepted":
                continue
            slot = o[key]
            slots.setdefault(slot["resource"], []).append((slot["start"], slot["end"]))
            assert o["pick"]["end"] <= o["load"]["start"]
            assert o["load"]["end"] + direct_seconds(o["lat"], o["lon"]) <= o["due"]
        for intervals in slots.values():
            intervals.sort()
            assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))


def test_free_gap_and_boundaries():
    assert earliest_slot([[(0, 10), (20, 30)]], 10, 10) == dict(resource=0, start=10, end=20)
    assert earliest_slot([[(0, 10), (20, 30)], []], 9, 12)["resource"] == 1


def test_shared_resources_and_stock():
    first, stock = admit([], 5, 0, CONFIG, [order("A", 3)])
    second, stock = admit(first, stock, 0, CONFIG, [order("B", 2), order("C", 1)])
    assert stock == 0
    assert [o["decision"] for o in second] == ["accepted", "accepted", "rejected"]
    assert_resources(second)
    assert stage(second[0], 0) == "picking"
    assert stage(second[0], second[0]["load"]["end"]) == "loaded"


def test_reject_does_not_reserve_and_deadline_is_inclusive():
    config = dict(CONFIG, pick_setup=1, pick_rate=1, load_setup=1, load_rate=1)
    # One crate needs 2 seconds of picking, 2 of loading and 120 of service.
    rows, stock = admit([], 5, 0, config, [order("A", 1, 7076), order("B", 1, 7077)], "fifo")
    assert rows[0]["decision"] == "accepted"
    assert rows[1]["decision"] == "rejected"
    assert stock == 4


def test_random_calendars_never_overlap():
    rng = Random(21)
    for _ in range(25):
        orders = [order(str(i), rng.randint(1, 8), rng.randint(0, 7200)) for i in range(50)]
        rows, stock = admit([], 120, 0, CONFIG, orders)
        assert_resources(rows)
        assert stock + sum(o["crates"] for o in rows if o["decision"] == "accepted") == 120


@pytest.fixture
def client(tmp_path, monkeypatch):
    from dispatch_engine import api, delivery, operations, storage, warehouse_api

    monkeypatch.setenv(
        "DELIVERY_TOKENS_JSON",
        '{"care":{"role":"care","actor_id":"ops"},"driver":{"role":"driver","actor_id":"driver-1"}}',
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'warehouse.db'}")
    storage.Base.metadata.create_all(engine)
    for module in (api, delivery, operations, warehouse_api):
        monkeypatch.setattr(module, "Session", sessionmaker(engine, expire_on_commit=False))
    with TestClient(api.app) as c:
        yield c
    engine.dispose()


def test_intake_cancel_and_handoff(client):
    assert client.get("/warehouse").status_code == 200
    assert client.post("/v1/warehouses", headers=DRIVER, json={}).status_code == 403
    x = client.post("/v1/warehouses", headers=CARE, json={"stock": 10}).json()
    path = "/v1/warehouses/" + x["id"]

    def post(suffix, **body):
        nonlocal x
        response = client.post(path + suffix, headers=CARE, json=dict(version=x["version"], **body))
        assert response.status_code == 200, response.text
        x = response.json()

    post("/intake", orders=[order("A", 3), order("B", 3), order("C", 3)])
    assert x["available"] == 1
    assert (
        client.post(
            path + "/intake", headers=CARE, json=dict(version=1, orders=[order("D")])
        ).status_code
        == 409
    )
    post("/cancel/C")
    assert x["available"] == 4 and x["orders"][2]["stage"] == "cancelled"
    assert (
        client.post(path + "/cancel/A", headers=CARE, json=dict(version=x["version"])).status_code
        == 409
    )
    assert (
        client.post(
            path + "/handoff", headers=CARE, json=dict(version=x["version"], refs=["A"])
        ).status_code
        == 409
    )
    post("/advance", seconds=3600)
    assert x["orders"][0]["stage"] == "loaded"
    post("/handoff", refs=["A", "B"])
    wave = client.get("/v1/waves/" + x["wave_id"], headers=CARE).json()
    assert len(wave["stops"]) == 2
    assert all(o["state"] == "dispatched" for o in wave["orders"])
    assert client.get("/v1/waves/" + x["wave_id"], headers=DRIVER).status_code == 200
    assert (
        client.post(
            path + "/handoff",
            headers=CARE,
            json=dict(version=x["warehouse"]["version"], refs=["A"]),
        ).status_code
        == 409
    )


def test_failed_handoff_rolls_back(client):
    x = client.post("/v1/warehouses", headers=CARE, json={}).json()
    path = "/v1/warehouses/" + x["id"]
    x = client.post(
        path + "/intake",
        headers=CARE,
        json=dict(version=x["version"], orders=[order("A", 12), order("B", 12)]),
    ).json()
    x = client.post(
        path + "/advance", headers=CARE, json=dict(version=x["version"], seconds=3600)
    ).json()
    response = client.post(
        path + "/handoff", headers=CARE, json=dict(version=x["version"], refs=["A", "B"])
    )
    assert response.status_code == 409
    assert client.get(path, headers=CARE).json() == x


def test_expired_loaded_orders_are_flagged(client):
    x = client.post("/v1/warehouses", headers=CARE, json={}).json()
    path = "/v1/warehouses/" + x["id"]
    x = client.post(
        path + "/intake", headers=CARE, json=dict(version=x["version"], orders=[order("A")])
    ).json()
    x = client.post(
        path + "/advance", headers=CARE, json=dict(version=x["version"], seconds=7200)
    ).json()
    assert x["orders"][0]["stage"] == "loaded"
    assert x["orders"][0]["at_risk"] and not x["orders"][0]["can_handoff"]
    response = client.post(
        path + "/handoff", headers=CARE, json=dict(version=x["version"], refs=["A"])
    )
    assert response.status_code == 409
    assert client.get(path, headers=CARE).json() == x
