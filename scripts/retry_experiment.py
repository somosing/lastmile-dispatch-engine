"""Paired stress test on simulated routes after a missed stop."""

from datetime import datetime, timedelta, timezone
from random import Random
from dispatch_engine.retry import insert_retry, itinerary


def experiment(n=1000, seed=42):
    rng = Random(seed)
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def job(minutes):
        return dict(stop=rng.randint(1, 5), due=(now + timedelta(minutes=minutes)).isoformat())

    counts = dict(cases=n, wait_first=0, append_last=0, insertion=0, baseline_feasible=0)
    for _ in range(n):
        target = job(rng.randint(17, 60))
        rest = [job(rng.randint(10, 35) + i * 10) for i in range(rng.randint(1, 4))]
        origin = target["stop"]
        counts["baseline_feasible"] += int(bool(itinerary(rest, target, origin, now, 15)))
        counts["wait_first"] += int(bool(itinerary([target] + rest, target, origin, now, 15)))
        counts["append_last"] += int(bool(itinerary(rest + [target], target, origin, now, 15)))
        counts["insertion"] += int(bool(insert_retry(rest, target, origin, now, 15)))
    return counts


if __name__ == "__main__":
    print(experiment())
