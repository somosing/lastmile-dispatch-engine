from scripts.history_benchmark import seed
from dispatch_engine import depot
from dispatch_engine.order_store import OrderRow
from dispatch_engine.order_queries import DeliveryTotals
from test_depot import call
from test_connected import prepare, PATH


def test_history_pages_are_scoped_and_keep_exceptions_visible(call):
    with call.sessions.begin() as s:
        tenant = seed(s, 230)
        for name, role in [
            ("dispatch-1", "dispatch"),
            ("warehouse-1", "warehouse"),
            ("customer-1", "customer"),
        ]:
            token = "synthetic-" + role
            s.add(depot.Account(digest=depot.digest(token), depot=tenant, name=name, role=role))
            call.keys["synthetic-" + role] = token
        all_rows = s.query(OrderRow).filter_by(depot=tenant).all()
        pending = {r.ref for r in all_rows if r.handover_pending}
        disputed = {r.ref for r in all_rows if r.handover_disputed}
        terminal = {r.ref for r in all_rows if r.state in ("delivered", "cancelled", "returned")}
        customer_refs = {r.ref for r in all_rows if r.customer == "customer-1"}
        assert pending and disputed
    board = call("synthetic-dispatch")
    refs = {o["ref"] for o in board["orders"]}
    assert pending | disputed <= refs
    assert len(refs) < len(all_rows)
    cursor = board["history_before"]
    history = set()
    while cursor:
        page = call("synthetic-dispatch", f"/history?before={cursor}&limit=17")
        new = {o["ref"] for o in page["orders"]}
        assert not new & history
        history |= new
        cursor = page["history_before"]
    assert terminal <= refs | history
    customer = call("synthetic-customer")
    assert all(o["ref"] in customer_refs for o in customer["orders"])
    page = call("synthetic-customer", "/history?before=99999&limit=2")
    assert all(o["ref"] in customer_refs and "driver" not in o for o in page["orders"])
    call("outside", "/history?before=99999&limit=100")
    call("synthetic-dispatch", "/history?before=99999&limit=101", status=422)


def test_discrepancy_resolution_is_scoped_and_audited(call):
    prepare(call)
    call("driver-1", PATH, dict(action="deliver", version=7, cash=dict(cents=1227)))
    call("warehouse-1", PATH + "/handover", dict(cents=1200))
    path = PATH + "/resolve-handover"
    call("warehouse-1", path, dict(reason="Count reviewed with supervisor"), 403)
    call("dispatch-1", path, dict(reason="short"), 422)
    result = call("dispatch-1", path, dict(reason="Count reviewed with supervisor"))
    assert not result["matched"]
    assert result["resolution"]["actor"] == "dispatch-1"
    assert result["variance"] == -27
    call("dispatch-1", path, dict(reason="Second resolution attempt"), 409)
    assert call("dispatch-1")["orders"][0]["handover"]["resolution"] == result["resolution"]
    with call.sessions() as s:
        total = s.query(DeliveryTotals).one()
        assert (total.delivered, total.on_time) == (1, 1)


def test_legacy_delivery_updates_lifetime_stats_once(call):
    from uuid import uuid4

    call("customer-1", "/orders", dict(key=str(uuid4()), stop=1, crates=1))
    path = "/orders/MS-1001"
    call("warehouse-1", path, dict(action="pick", version=1))
    call("warehouse-1", path, dict(action="pack", version=2))
    call("dispatch-1", "/dispatch", {})
    call("driver-1", path, dict(action="deliver", version=4))
    call("driver-1", path, dict(action="deliver", version=4), 409)
    stats = call("dispatch-1", "/overview")["delivery_stats"]
    assert stats == dict(delivered=1, on_time=1)


def test_projection_audit_detects_drift(call):
    from dispatch_engine.projection_check import check

    prepare(call)
    call("driver-1", PATH, dict(action="deliver", version=7, cash=dict(cents=1227)))
    with call.sessions.begin() as s:
        assert check(s)["ok"]
        row = s.query(OrderRow).filter_by(ref="MS-1001").one()
        row.handover_pending = False
        result = check(s)
        assert not result["ok"] and result["issues"]["handover_pending"] == 1
