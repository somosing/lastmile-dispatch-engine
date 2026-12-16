"""Compare two admission policies on identical synthetic warehouse backlogs."""

import argparse
import json
from random import Random

from dispatch_engine.warehouse import admit

CONFIG = dict(pickers=2, bays=1, pick_setup=60, pick_rate=90, load_setup=60, load_rate=45)


def experiment(days=300, seed=42):
    rng = Random(seed)
    totals = {
        p: dict(accepted=0, rejected=0, stock_left=0, loaded_seconds=0)
        for p in ("fifo", "deadline")
    }
    incoming_count = 0
    for _ in range(days):
        incoming = [
            dict(
                ref=f"O{i}",
                crates=rng.randint(1, 8),
                lat=51.960 + rng.uniform(-0.02, 0.02),
                lon=7.630 + rng.uniform(-0.03, 0.03),
                age_seconds=rng.randint(0, 115) * 60,
            )
            for i in range(rng.randint(25, 50))
        ]
        incoming_count += len(incoming)
        for policy in totals:
            rows, stock = admit([], 160, 0, CONFIG, incoming, policy)
            accepted = [o for o in rows if o["decision"] == "accepted"]
            totals[policy]["accepted"] += len(accepted)
            totals[policy]["rejected"] += len(rows) - len(accepted)
            totals[policy]["stock_left"] += stock
            totals[policy]["loaded_seconds"] += sum(
                o["load"]["end"] - o["load"]["start"] for o in accepted
            )
    for result in totals.values():
        result["accepted_pct"] = round(100 * result["accepted"] / incoming_count, 2)
    return dict(
        seed=seed,
        backlogs=days,
        incoming_orders=incoming_count,
        config=CONFIG,
        stock_per_backlog=160,
        policies=totals,
        scope="All orders already waiting at time zero. Direct trips only, no fleet contention.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be positive")
    print(json.dumps(experiment(args.days, args.seed), indent=2))
