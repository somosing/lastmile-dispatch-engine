"""Contract checks use a temporary SQLite database. Run browser checks against PostgreSQL."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from dispatch_engine.domain import Order, Vehicle, Problem, Route, Stop, evaluate
from dispatch_engine.solver import greedy, optimize
from dispatch_engine.recovery import RecoveryStop, recovery_options

CARE = {"Authorization": "Bearer care"}
DRIVER = {"Authorization": "Bearer driver"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from dispatch_engine import api, delivery, operations, storage

    monkeypatch.setenv(
        "DELIVERY_TOKENS_JSON",
        '{"care":{"role":"care","actor_id":"ops"},"driver":{"role":"driver","actor_id":"driver-1"},"other":{"role":"driver","actor_id":"driver-2"}}',
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'ops.db'}")
    storage.Base.metadata.create_all(engine)
    for module in (api, delivery, operations):
        monkeypatch.setattr(module, "Session", sessionmaker(engine, expire_on_commit=False))
    with TestClient(api.app) as c:
        yield c
    engine.dispose()


def create(client):
    return "/v1/waves/" + client.post("/v1/waves", headers=CARE).json()["id"]


def update(c, path, action, ref="A", qty=1, status=200, version=None):
    if version is None:
        version = c.get(path, headers=CARE).json()["version"]
    body = dict(action=action, version=version, ref=ref)
    if action == "accept":
        body["order"] = dict(ref=ref, lat=51.961, lon=7.633, crates=qty)
    r = c.post(path, headers=CARE, json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_reservations_and_conflicts(client):
    path = create(client)
    update(client, path, "accept", qty=12)
    update(client, path, "accept", ref="B", qty=12, version=1, status=409)
    update(client, path, "accept", ref="B", qty=12)
    update(client, path, "accept", ref="C", status=409)
    update(client, path, "pack", status=409)
    update(client, path, "dispatch", status=409)
    update(client, path, "cancel")
    update(client, path, "cancel", status=409)
    state = client.get(path, headers=CARE).json()
    assert state["stock"] == 12
    order = state["orders"][0]
    assert datetime.fromisoformat(order["due"]) - datetime.fromisoformat(
        order["accepted"]
    ) == timedelta(minutes=120)


def test_over_capacity_is_atomic(client):
    path = create(client)
    for ref in ["A", "B"]:
        for action in ["accept", "pick", "pack", "load"]:
            update(client, path, action, ref, 12)
    update(client, path, "dispatch", status=409)
    assert not client.get(path, headers=CARE).json()["batch_id"]
    assert client.get("/v1/dispatch/batches").json()["batches"] == []


def test_access_and_replay(client):
    path = create(client)
    assert client.get(path).status_code == 401
    assert client.post("/v1/waves", headers=DRIVER).status_code == 403
    for action in ["accept", "pick", "pack", "load", "dispatch"]:
        update(client, path, action)
    assert client.get(path, headers={"Authorization": "Bearer other"}).status_code == 404
    route = client.get(path, headers=DRIVER).json()
    assert set(route) == {"stops"}
    url = "/v1/deliveries/" + route["stops"][0]["id"] + "/events"
    body = dict(event_id=str(uuid4()), expected_version=1, action="arrived")
    assert client.post(url, headers=CARE, json=body).status_code == 403
    assert not client.post(url, headers=DRIVER, json=body).json()["duplicate"]
    assert client.post(url, headers=DRIVER, json=body).json()["duplicate"]
    body["action"] = "delivered"
    assert client.post(url, headers=DRIVER, json=body).status_code == 409


def test_completion_is_hard():
    problem = Problem(
        (0, 0), (Order("A", 0, 0, 1, 1, deadline=119),), (Vehicle("V", 2, 2),), hard_deadlines=True
    )
    for solver in (greedy, optimize):
        assert solver(problem).dropped == ("A",)
    with pytest.raises(ValueError, match="deadline"):
        evaluate(problem, (Route("V", (Stop("A", 0),)),), ())


def test_retry_across_midnight():
    start = datetime(2026, 1, 1, 23, 59, tzinfo=timezone.utc)

    def stop(name, seconds):
        return RecoveryStop(name, 0, 0, start, start + timedelta(seconds=seconds), 60)

    def plan(deadline):
        return recovery_options(
            [stop("B", 120)],
            stop("A", deadline),
            (0, 0),
            (0, 0),
            start,
            start + timedelta(minutes=3),
            25,
            1,
        )

    assert not plan(60)["append_baseline"]["feasible"]
    assert plan(60)["recommended"]["schedule"][0]["order_ref"] == "A"
    assert plan(59)["recommended"] is None
