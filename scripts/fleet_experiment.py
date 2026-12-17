"""Compare first-fit and insertion on identical synthetic fleet backlogs."""

import argparse
import json
from random import Random

from dispatch_engine.fleet import plan, receive
from dispatch_engine.fleet_api import FleetConfig


def experiment(scenarios=100, seed=42):
    rng = Random(seed)
    config = FleetConfig(stock=180, vans=3, bays=2).model_dump()
    totals = {
        p: dict(planned=0, unassigned=0, distance_m=0, routes=0, full=0)
        for p in ("sequential", "insertion", "adaptive")
    }
    received = rejected = paired = baseline_m = adaptive_m = 0
    for _ in range(scenarios):
        incoming = [
            dict(
                ref=f"O{i}",
                crates=rng.randint(2, 8),
                lat=51.960 + rng.uniform(-0.025, 0.025),
                lon=7.630 + rng.uniform(-0.04, 0.04),
                age_seconds=rng.randint(0, 95) * 60,
            )
            for i in range(rng.randint(12, 24))
        ]
        rows, _ = receive([], config["stock"], 0, config, incoming)
        received += len(rows)
        rejected += sum(o["decision"] == "rejected" for o in rows)
        results = {}
        for policy in totals:
            result = plan(rows, 0, config, [], policy)
            results[policy] = result
            count = result["planned_orders"]
            totals[policy]["planned"] += count
            totals[policy]["unassigned"] += len(result["unassigned"])
            totals[policy]["distance_m"] += result["distance_m"]
            totals[policy]["routes"] += len(result["routes"])
            totals[policy]["full"] += int(not result["unassigned"])
        if not any(results[p]["unassigned"] for p in ("sequential", "adaptive")):
            paired += 1
            baseline_m += results["sequential"]["distance_m"]
            adaptive_m += results["adaptive"]["distance_m"]
    for result in totals.values():
        result["planned_share_of_received_pct"] = round(100 * result["planned"] / received, 2)
    return dict(
        seed=seed,
        scenarios=scenarios,
        received=received,
        intake_rejected=rejected,
        config=config,
        policies=totals,
        paired_full_scenarios=paired,
        paired_sequential_m=baseline_m,
        paired_adaptive_m=adaptive_m,
        paired_distance_reduction_pct=round(100 * (1 - adaptive_m / baseline_m), 2)
        if baseline_m
        else None,
        scope="Synthetic depot, three vans, two bays, fixed picking, geometric travel. "
        "Full means all intake-accepted orders were planned.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.scenarios < 1:
        parser.error("--scenarios must be positive")
    print(json.dumps(experiment(args.scenarios, args.seed), indent=2))
