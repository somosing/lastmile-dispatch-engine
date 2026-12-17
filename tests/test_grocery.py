from uuid import uuid4
from test_depot import call
from dispatch_engine import depot, grocery
import csv


def populate(call):
    with call.sessions.begin() as s:
        a = s.get(depot.Account, depot.digest(call.keys["dispatch-1"]))
        with grocery.files("dispatch_engine").joinpath("groceries.csv").open() as f:
            grocery.load_catalog(
                s, s.get(depot.Depot, a.depot), a, [grocery.Article(**r) for r in csv.DictReader(f)]
            )
    return dict(
        key=str(uuid4()),
        street="Testweg 4",
        postcode="48143",
        items=[dict(sku="W01", qty=1), dict(sku="B01", qty=2)],
        total=1227,
    )


def stock(call):
    return {p["sku"]: p["available"] for p in call("customer-1", "/catalog")["items"]}


def test_grocery_atomicity_and_cancellation(call):
    b = populate(call)
    assert len(stock(call)) == 48
    assert not call("outside", "/catalog")["items"]
    call("driver-1", "/checkout", b, 403)
    call("customer-1", "/checkout", dict(b, total=1), 409)
    call("customer-1", "/checkout", dict(b, postcode="99999"), 422)
    call("customer-1", "/checkout", dict(b, items=b["items"] + [dict(sku="W02", qty=50)]), 409)
    assert stock(call)["B01"] == 30
    assert call("customer-1", "/checkout", b) == call("customer-1", "/checkout", b)
    call("customer-1", "/checkout", dict(b, street="Testweg 5"), 409)
    assert stock(call)["B01"] == 28
    assert not call("customer-2")["orders"]
    assert call("customer-1")["orders"][0]["pfand"] == 330
    assert "address" not in call("warehouse-1")["orders"][0]
    call("customer-1", "/orders/MS-1001", dict(action="cancel", version=1))
    assert stock(call)["W01"] == 35 and stock(call)["B01"] == 30
    assert call("warehouse-1")["stock"] == 180


def test_grocery_return(call):
    b = populate(call)
    call("customer-1", "/checkout", b)
    path = "/orders/MS-1001"
    call("warehouse-1", path, dict(action="pick", version=1))
    for v, sku in enumerate(["W01", "B01", "B01"], 2):
        call("warehouse-1", path + "/scan", dict(sku=sku, version=v))
    call("warehouse-1", path, dict(action="pack", version=5))
    call("dispatch-1", "/dispatch", {})
    assert call("driver-1")["orders"][0]["address"].startswith("Testweg")
    call("driver-1", path, dict(action="absent", version=7))
    assert "address" not in call("driver-1")["orders"][0]
    call("care-1", path, dict(action="return", version=8))
    assert stock(call)["W01"] == 34
    call("warehouse-1", path, dict(action="restock", version=9))
    call("warehouse-1", path, dict(action="restock", version=9), 409)
    assert stock(call)["W01"] == 34
    req = dict(key=str(uuid4()), sku="W01", qty=1, reason="release")
    call("customer-1", "/inventory", req, 403)
    for _ in range(2):
        assert call("warehouse-1", "/inventory", req) == dict(available=35, held=0)
    call("warehouse-1", "/inventory", dict(req, key=str(uuid4())), 409)
    call("warehouse-1", "/inventory", dict(req, reason="damage"), 409)


def test_pick_verification(call):
    call("customer-1", "/checkout", populate(call))
    path = "/orders/MS-1001"
    scan = path + "/scan"
    req = dict(version=2, sku="W01")
    call("warehouse-1", scan, dict(req, version=1), 409)
    call("warehouse-1", path, dict(action="pick", version=1))
    for role in ["customer-1", "dispatch-1", "care-1", "driver-1"]:
        call(role, scan, req, 403)
    call("warehouse-1", scan, dict(req, sku="W02"), 409)
    call("warehouse-1", scan, dict(req, action="remove"), 409)
    assert call("warehouse-1", scan, req) == dict(version=3, picked={"W01": 1})
    call("warehouse-1", scan, req, 409)
    call("warehouse-1", scan, dict(req, version=3), 409)
    call("warehouse-1", path, dict(action="pack", version=3), 409)
    order = call("warehouse-1")["orders"][0]
    assert order["picked"] == {"W01": 1}
    assert order["events"][-1]["scan"] == "W01"
    for role in ["care-1", "customer-1"]:
        public = call(role)["orders"][0]
        assert "picked" not in public and len(public["events"]) == 2
    assert not call("warehouse-1", scan, dict(req, action="remove", version=3))["picked"]
    assert stock(call)["W01"] == 34
