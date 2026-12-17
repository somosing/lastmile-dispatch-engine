"""Audit slot-only and shift-aware schedules on paired synthetic demand."""

import json
from random import Random
from dispatch_engine.fleet import plan
from dispatch_engine.warehouse import DEPOT

FLEET = [
    dict(slots=8, payload_kg=95, seconds=2400),
    dict(slots=14, payload_kg=180, seconds=3600),
    dict(slots=20, payload_kg=280, seconds=7200),
]


def scenario(seed):
    rng = Random(seed)
    return [
        dict(
            ref=f"M{i}",
            lat=DEPOT[0] + rng.uniform(-0.027, 0.027),
            lon=DEPOT[1] + rng.uniform(-0.045, 0.045),
            decision="accepted",
            due=rng.randint(3000, 7200),
            pick=dict(end=0),
            crates=n,
            grams=n * rng.choice([6000, 10000, 15000, 17000]),
        )
        for i in range(12)
        for n in [rng.randint(1, 4)]
    ]


def run(count=100):
    output = {}
    for mode in ("slot_only", "shift_aware"):
        stats = dict(orders=0, planned=0, routes=0, invalid_routes=0, orders_on_valid_routes=0)
        config = dict(vans=3, bays=2, shift_end=10800, load_setup=60, load_rate=45)
        for seed in range(count):
            jobs = scenario(seed)
            fleet = Random(seed + 50000).sample(FLEET, len(FLEET))
            if mode == "shift_aware":
                config["fleet"] = fleet
            indexed = {o["ref"]: o for o in jobs}
            stats["orders"] += len(jobs)
            for route in plan(jobs, 0, config, [])["routes"]:
                v = fleet[route["van"]]
                stops = [indexed[x["ref"]] for x in route["stops"]]
                stats["routes"] += 1
                stats["planned"] += len(stops)
                if (
                    sum(x["crates"] for x in stops) > v["slots"]
                    or sum(x["grams"] for x in stops) > 1000 * v["payload_kg"]
                    or route["return_at"] > v["seconds"]
                ):
                    stats["invalid_routes"] += 1
                else:
                    stats["orders_on_valid_routes"] += len(stops)
        output[mode] = stats
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
