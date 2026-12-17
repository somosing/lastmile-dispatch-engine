from uuid import uuid4
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
from dispatch_engine.day import replay


@pytest.fixture
def call(tmp_path, monkeypatch):
    from dispatch_engine import api, depot

    engine = create_engine(f"sqlite:///{tmp_path / 'roles.db'}")
    depot.Base.metadata.create_all(engine)
    monkeypatch.setattr(depot, "Session", sessionmaker(engine, expire_on_commit=False))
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
            return r.json()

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
