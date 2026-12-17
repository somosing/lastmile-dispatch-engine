"""Paired 30-day synthetic fleet sizing comparison."""

import json
from dispatch_engine.day import replay


def summary(vans, policy):
    runs = [replay(seed, policy, vans=vans) for seed in range(30)]
    totals = {
        k: round(sum(r[k] for r in runs), 2)
        for k in (
            "received",
            "scheduled",
            "rejected",
            "unassigned",
            "trips",
            "cost_eur",
            "distance_km",
        )
    }
    return dict(
        vans=vans,
        policy=policy,
        **totals,
        coverage_pct=round(100 * totals["scheduled"] / totals["received"], 2),
        cost_per_scheduled=round(totals["cost_eur"] / totals["scheduled"], 2),
    )


if __name__ == "__main__":
    print(
        json.dumps([summary(v, p) for v in (2, 3, 4) for p in ("sequential", "adaptive")], indent=2)
    )
