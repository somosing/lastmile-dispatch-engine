"""Verify concurrent intake cannot reserve the same stock twice on PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import os

BASE = "http://127.0.0.1:" + str(int(os.getenv("DEMO_PORT", "8000"))) + "/v1/warehouses"


def request(path, body=None):
    req = Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer demo-care-token", "Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=15) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


status, depot = request("", {"stock": 10})
assert status == 200
path = "/" + depot["id"]
barrier = Barrier(2)


def reserve(ref):
    barrier.wait()
    return request(
        path + "/intake", dict(version=1, orders=[dict(ref=ref, crates=8, lat=51.960, lon=7.630)])
    )[0]


with ThreadPoolExecutor(max_workers=2) as pool:
    statuses = list(pool.map(reserve, ["A", "B"]))
assert sorted(statuses) == [200, 409], statuses
_, result = request(path)
assert result["available"] == 2 and len(result["orders"]) == 1, result
print("PASS: concurrent intake returned 200 and 409; two crates remain")
