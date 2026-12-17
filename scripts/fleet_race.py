"""Check that concurrent publish and release requests cannot duplicate trips."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import os

BASE = "http://127.0.0.1:" + str(int(os.getenv("DEMO_PORT", "8000"))) + "/v1/fleets"


def request(path, body=None):
    req = Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer demo-care-token", "Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=30) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def race(path, body):
    barrier = Barrier(2)

    def send(_):
        barrier.wait()
        return request(path, body)[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(send, range(2)))
    assert sorted(statuses) == [200, 409], statuses


status, board = request("", dict(vans=2, bays=1))
assert status == 200
path = "/" + board["id"]
status, board = request(
    path + "/intake",
    dict(
        version=board["version"],
        orders=[dict(ref=r, crates=12, lat=51.960, lon=7.630) for r in ("A", "B")],
    ),
)
assert status == 200
race(path + "/publish", dict(version=board["version"]))
_, board = request(path)
assert len(board["trips"]) == 2
status, board = request(path + "/advance", dict(version=board["version"], seconds=86400))
assert status == 200
race(path + "/release", dict(version=board["version"]))
_, board = request(path)
assert sum(t["status"] == "released" for t in board["trips"]) == 1
print("PASS: concurrent publication and release each returned 200 and 409")
