"""One pre-loading disruption per independent synthetic fleet board."""

import json
from random import Random

from dispatch_engine.fleet import plan, receive, recover
from dispatch_engine.fleet_api import FleetConfig


def experiment(n=200, seed=42):
    rng = Random(seed)
    cfg = FleetConfig(stock=180).model_dump()
    stats = {
        k: dict(
            scenarios=0, affected=0, original_groups=0, replanned=0, changed_van=0, unassigned=0
        )
        for k in ("traffic", "breakdown")
    }
    for i in range(n):
        incoming = [
            dict(
                ref=str(j),
                crates=rng.randint(2, 7),
                lat=51.96 + rng.uniform(-0.025, 0.025),
                lon=7.63 + rng.uniform(-0.04, 0.04),
                age_seconds=rng.randint(0, 60) * 60,
            )
            for j in range(12)
        ]
        rows, _ = receive([], 180, 0, cfg, incoming)
        trips = plan(rows, 0, cfg, [])["routes"]
        by_ref = {o["ref"]: o for o in rows}
        for j, t in enumerate(trips):
            t.update(id=str(j), status="planned")
            for stop in t["stops"]:
                by_ref[stop["ref"]]["trip_id"] = t["id"]
        kind = "traffic" if i % 2 else "breakdown"
        report, _, _ = recover(rows, trips, 0, cfg, kind, rng.choice(trips)["van"], 90, 15)
        s = stats[kind]
        s["scenarios"] += 1
        s["affected"] += report["affected"]
        s["original_groups"] += report["baseline"]
        s["replanned"] += report["planned"]
        s["changed_van"] += len(report["reassigned"])
        s["unassigned"] += len(report["unassigned"])
    return dict(seed=seed, results=stats)


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
