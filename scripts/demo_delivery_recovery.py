"""Run a synthetic delivery through failure, care review, retry and completion."""
import json
import os
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = os.getenv("DELIVERY_DEMO_URL", "http://127.0.0.1:8000").rstrip("/")
CARE = "demo-care-token"
DRIVER = "demo-driver-token"


def request(path, payload=None, token=None, key=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    try:
        with urlopen(Request(BASE + path, data=data, headers=headers), timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode()}") from exc


def event(delivery_id, version, action, token, **fields):
    body = {"event_id": str(uuid4()), "expected_version": version, "action": action, **fields}
    return request(f"/v1/deliveries/{delivery_id}/events", body, token)["delivery"]


def main():
    start = datetime.now(timezone.utc)
    order_ref = "DEMO-" + uuid4().hex[:8]
    batch = request("/v1/dispatch/batches", {
        "depot": [51.96, 7.63],
        "orders": [{"id": order_ref, "lat": 51.962, "lon": 7.635,
                    "grams": 20000, "crates": 2, "deadline": 7200}],
        "vehicles": [{"id": "van-1", "grams": 600000, "crates": 60}],
        "strategy": "greedy",
        "hard_deadlines": True,
    }, key=str(uuid4()))
    deadline = time.monotonic() + 90
    while batch["status"] in ("QUEUED", "RUNNING"):
        if time.monotonic() >= deadline:
            raise RuntimeError("Dispatch did not complete within 90 seconds")
        time.sleep(1)
        batch = request("/v1/dispatch/batches/" + batch["id"])
    if batch["status"] != "COMPLETED":
        raise RuntimeError("Dispatch failed: " + str(batch.get("error")))

    run = request(f"/v1/delivery-runs/{batch['id']}/import", {
        "dispatch_at": start.isoformat(),
        "driver_by_vehicle": {"van-1": "driver-1"},
        "address_by_order": {order_ref: "Demo Street 1, Muenster"},
        "items_by_order": {order_ref: [{"sku": "DEMO-WATER-12", "quantity": 2}]},
    }, CARE)
    if not run["deliveries"]:
        raise RuntimeError("The order was not planned")
    delivery = run["deliveries"][0]
    ident = delivery["id"]
    print("Assigned:", order_ref, ident)
    delivery = event(ident, delivery["version"], "arrived", DRIVER)
    delivery = event(ident, delivery["version"], "attempt_failed", DRIVER,
                     reason="CUSTOMER_UNAVAILABLE")
    found = request("/v1/deliveries?" + urlencode({"order_ref": order_ref}), token=CARE)
    print("Care search:", found["deliveries"][0]["status"])
    retry_at = datetime.now(timezone.utc) + timedelta(seconds=2)
    delivery = event(ident, delivery["version"], "retry_scheduled", CARE,
                     retry_at=retry_at.isoformat())
    time.sleep(max(0, (retry_at - datetime.now(timezone.utc)).total_seconds()) + 0.2)
    delivery = event(ident, delivery["version"], "delivered", DRIVER)
    history = request(f"/v1/deliveries/{ident}", token=CARE)
    print("Final status:", delivery["status"])
    print("History:", " -> ".join(e["action"] for e in history["events"]))
    print("Dashboard:", BASE + "/care")


if __name__ == "__main__":
    main()
