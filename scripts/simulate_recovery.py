"""Compare appending a retry with feasible insertion on synthetic routes."""
import argparse
import json
import random
from datetime import datetime, timedelta, timezone

from dispatch_engine.recovery import RecoveryStop, distance_m, recovery_options


def simulate(count: int, seed: int):
    rng = random.Random(seed)
    start = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)
    depot = (51.960, 7.630)
    rows = []
    for scenario in range(count):
        position = (51.965 + rng.uniform(-0.005, 0.005), 7.639 + rng.uniform(-0.005, 0.005))
        remaining = []
        size = rng.randint(4, 12)
        for i in range(size):
            lat = 51.965 + rng.uniform(-0.015, 0.015)
            lon = 7.639 + rng.uniform(-0.020, 0.020)
            remaining.append(RecoveryStop(f"O{i:02}", lat, lon, start,
                start + timedelta(minutes=rng.randint(20, 70)), rng.randint(60, 180)))
        # Both policies start from the same nearest-neighbor route.
        ordered, point = [], position
        while remaining:
            next_stop = min(remaining, key=lambda s: distance_m(point, (s.lat, s.lon), 1.35))
            remaining.remove(next_stop)
            ordered.append(next_stop)
            point = (next_stop.lat, next_stop.lon)
        failed = RecoveryStop("FAILED", position[0] + rng.uniform(-0.004, 0.004),
            position[1] + rng.uniform(-0.004, 0.004),
            start + timedelta(seconds=rng.randint(0, 900)),
            start + timedelta(minutes=rng.randint(15, 55)), rng.randint(60, 180))
        result = recovery_options(ordered, failed, position, depot, start,
                                  start + timedelta(minutes=90), 25, 1.35)
        baseline, proposed = result["append_baseline"], result["recommended"]
        rows.append({"scenario": scenario, "append_feasible": baseline["feasible"],
                     "insertion_feasible": proposed is not None,
                     "append_distance_m": baseline["distance_m"],
                     "insertion_distance_m": proposed["distance_m"] if proposed else None})
    paired = [r for r in rows if r["append_feasible"] and r["insertion_feasible"]]
    baseline_distance = sum(r["append_distance_m"] for r in paired)
    proposed_distance = sum(r["insertion_distance_m"] for r in paired)
    return {
        "synthetic_scenarios": count, "seed": seed,
        "append_feasible": sum(r["append_feasible"] for r in rows),
        "insertion_feasible": sum(r["insertion_feasible"] for r in rows),
        "neither_feasible": sum(not r["insertion_feasible"] for r in rows),
        "paired_feasible_scenarios": len(paired),
        "paired_append_distance_m": baseline_distance,
        "paired_insertion_distance_m": proposed_distance,
        "paired_distance_reduction_pct": round(100 * (baseline_distance - proposed_distance) /
            baseline_distance, 2) if baseline_distance else None,
        "scope": "Synthetic geometric estimates; fixed remaining order, one vehicle, one retry",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.scenarios < 1:
        parser.error("--scenarios must be positive")
    print(json.dumps(simulate(args.scenarios, args.seed), indent=2))
