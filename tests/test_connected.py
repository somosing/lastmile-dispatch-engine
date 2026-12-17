from datetime import timedelta
from time import time
from uuid import uuid4

from test_depot import call
from test_grocery import populate, stock
from test_identity import env, PASSWORD
from dispatch_engine import identity, depot, resources, tracking
from dispatch_engine.storage import now

PATH = "/orders/MS-1001"


def prepare(call):
    call("customer-1", "/checkout", populate(call))
    call("warehouse-1", PATH, dict(action="pick", version=1))
    for v, sku in enumerate(["B01", "B01", "W01"], 2):
        call("warehouse-1", PATH + "/scan", dict(version=v, sku=sku))
    call("warehouse-1", PATH, dict(action="pack", version=5))
    call("dispatch-1", "/dispatch", {})


def test_return_credit_and_blind_handover(call):
    prepare(call)
    req = dict(action="deliver", version=7)
    call("driver-1", PATH, req, 422)
    payment = dict(cents=897, empties=[dict(sku="W01", qty=1)])
    for wrong in [dict(payment, cents=0), dict(cents=567, empties=[dict(sku="W01", qty=2)])]:
        call("driver-1", PATH, dict(req, cash=wrong), 409)
    call("driver-1", PATH, dict(req, cash=payment))
    call("driver-1", PATH, dict(req, cash=payment), 409)
    row = call("customer-1")["orders"][0]
    assert row["receipt"]["credit"] == 330
    assert row["receipt"]["cents"] == 897
    assert stock(call)["W01"] == 34
    assert not call("customer-2")["orders"]
    assert call("warehouse-1")["orders"][0]["receipt"] is True
    assert "driver-1" not in {x["driver"] for x in call("dispatch-1", "/overview")["free"]}
    path = PATH + "/handover"
    call("driver-1", path, payment, 403)
    result = call("warehouse-1", path, dict(cents=895))
    assert "driver-1" in {x["driver"] for x in call("dispatch-1", "/overview")["free"]}
    assert not result["matched"] and result["variance"] == -2
    call("warehouse-1", path, payment, 409)
    assert "handover" not in call("customer-1")["orders"][0]
    assert call("dispatch-1")["orders"][0]["handover"] == result


def test_replan_from_live_position(call):
    prepare(call)
    path = "/routes/driver-1/replan"
    call("dispatch-1", path, {}, 409)
    call("driver-1", "/location", dict(lat=51.96, lon=7.63, accuracy=10), 204)
    call("driver-1", path, {}, 403)
    assert call("dispatch-1", path, dict(traffic_factor=1.5))["stops"] == 1
    assert call("driver-1")["orders"][0]["version"] == 8
    with call.sessions.begin() as s:
        s.query(tracking.Position).one().received = int(time()) - 130
    call("dispatch-1", path, {}, 409)


def shift():
    return dict(
        driver="driver-1",
        vehicle="MS-1",
        start=(now() - timedelta(minutes=5)).isoformat(),
        end=(now() + timedelta(hours=3)).isoformat(),
        slots=3,
        payload_kg=30,
    )


def test_settings_version_and_shift_conflicts(env):
    req, login, _ = env
    identity.create_organisation("West", "admin@west.test", PASSWORD)
    admin = login("admin@west.test")
    path = "/v1/organisation/resources"
    req(
        "POST",
        "/v1/organisation/members",
        admin,
        dict(role="driver", email="driver@west.test", password=PASSWORD),
        201,
    )
    driver = login("driver@west.test")
    req("GET", path, driver, status=403)
    cfg = req("GET", path, admin)
    cfg.update(scheduled=True, shifts=[shift()])
    req("POST", path, admin, dict(cfg, shifts=[shift(), shift()]), 409)
    assert req("POST", path, admin, cfg)["version"] == 1
    req("POST", path, admin, cfg, 409)
    assert req("GET", "/v1/depot/overview", admin)["free"][0]["vehicle"] == "MS-1"
    identity.create_organisation("East", "admin@east.test", PASSWORD)
    assert not req("GET", path, login("admin@east.test"))["shifts"]


def test_directory_capacity_and_privacy(call, monkeypatch):
    b = populate(call)
    a = dict(postcode=b["postcode"], street=b["street"], lat=51.962, lon=7.633)

    def configure(**fields):
        with call.sessions.begin() as s:
            d = s.get(depot.Account, depot.digest(call.keys["dispatch-1"])).depot
            s.merge(
                resources.Rules(
                    depot=d,
                    settings=dict(
                        version=1,
                        scheduled=True,
                        strict=True,
                        addresses=[a],
                        shifts=[dict(shift(), **fields)],
                    ),
                )
            )

    configure(payload_kg=17)
    call("customer-1", "/checkout", b, 409)
    assert stock(call)["W01"] == 35
    configure(slots=1)
    call("customer-1", "/checkout", b, 409)
    configure(end=(now() + timedelta(seconds=30)).isoformat())
    call("customer-1", "/checkout", b, 409)
    configure()
    call("customer-1", "/checkout", dict(b, street="Missing 42"), 422)
    seen = []

    def roads(points):
        seen.extend(points)
        return {(x, y): (100, 60) for x in points for y in points}

    monkeypatch.setenv("DEPOT_ROUTING", "osrm")
    monkeypatch.setattr("dispatch_engine.routing.road_legs", roads)
    call("customer-1", "/checkout", b)
    assert (51.962, 7.633) in seen
    assert "point" not in call("warehouse-1")["orders"][0]
    call("warehouse-1", PATH, dict(action="pick", version=1))
    for v, sku in enumerate(["B01", "B01", "W01"], 2):
        call("warehouse-1", PATH + "/scan", dict(version=v, sku=sku))
    call("warehouse-1", PATH, dict(action="pack", version=5))
    call("dispatch-1", "/dispatch", {})
    row = call("driver-1")["orders"][0]
    assert row["vehicle"] == "MS-1" and row["point"] == [51.962, 7.633]
    call("driver-1", PATH, dict(action="absent", version=7))
    assert "point" not in call("driver-1")["orders"][0]
    call("care-1", PATH, dict(action="retry", version=8))
    assert call("driver-1")["orders"][0]["point"] == row["point"]
    call("customer-1", "/checkout", dict(b, key=str(uuid4())), 409)


def test_invoice_reconciles_and_groups_cents():
    from dispatch_engine.settlement import invoice

    o = dict(
        items=[dict(sku="B01", qty=2, cents=99), dict(sku="W01", qty=1, cents=699)],
        pfand=330,
        receipt=dict(credit=330),
    )
    bill = dict(issuer="Test GmbH", tax_id="TEST", rates=dict(B01=700, W01=1900), deposit_rate=1900)
    lines = invoice(o, bill)["lines"]
    assert sum(x["gross"] for x in lines) == 897
    assert [x["tax"] for x in lines] == [13, 112]
    assert all(x["gross"] == x["net"] + x["tax"] for x in lines)


def test_grocery_depot_rejects_legacy_order(call):
    populate(call)
    call("customer-1", "/orders", dict(key=str(uuid4()), crates=1, stop=1), 409)
    assert call("customer-1")["grocery"]


def test_private_validation_does_not_echo_input(env):
    req, _, _ = env
    secret = "SENSITIVE" * 25
    response = req(
        "POST", "/v1/auth/login", body=dict(email="test@example.test", password=secret), status=422
    )
    assert secret not in str(response)


def test_last_van_does_not_strand_accepted_orders(call):
    b = populate(call)
    with call.sessions.begin() as s:
        d = s.get(depot.Account, depot.digest(call.keys["dispatch-1"])).depot
        s.add(
            resources.Rules(
                depot=d,
                settings=dict(
                    version=1,
                    scheduled=True,
                    strict=False,
                    addresses=[],
                    shifts=[dict(shift(), slots=8, payload_kg=80)],
                ),
            )
        )
    call("customer-1", "/checkout", b)
    call("customer-2", "/checkout", dict(b, key=str(uuid4())))
    call("warehouse-1", PATH, dict(action="pick", version=1))
    for v, sku in enumerate(["B01", "B01", "W01"], 2):
        call("warehouse-1", PATH + "/scan", dict(version=v, sku=sku))
    call("warehouse-1", PATH, dict(action="pack", version=5))
    assert "strand" in call("dispatch-1", "/dispatch", {}, 409)["detail"]
    assert [o["state"] for o in call("dispatch-1")["orders"]] == ["packed", "accepted"]
    call("customer-2", "/orders/MS-1002", dict(action="cancel", version=1))
    assert call("dispatch-1", "/dispatch", {})["orders"][0]["state"] == "assigned"
