"""Generate fictional grocery baskets and replay matched shifts without database writes."""

import argparse
import csv
import json
from importlib.resources import files
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean

from .day import replay
from .retry import STOPS
from .routing import depot_config, depot_mode


def baskets(seed, count=110):
    rng = Random(seed)
    with files("dispatch_engine").joinpath("groceries.csv").open(encoding="utf8") as f:
        products = list(csv.DictReader(f))
    drinks = [p for p in products if p["category"] == "Getränke"]
    other = [p for p in products if p not in drinks]
    orders = []
    for i in range(count):
        hour = rng.choices(range(8), weights=[6, 9, 16, 19, 10, 8, 13, 19])[0]
        zone = rng.choices(range(5), weights=[26, 19, 21, 18, 16])[0]
        lat, lon = STOPS[zone]
        cart = rng.sample(other, rng.randint(2, 8))
        if rng.random() < 0.75:
            cart += rng.sample(drinks, rng.randint(1, 2))
        cases = grams = subtotal = pfand = 0
        groups = {}
        items = {}
        for p in cart:
            qty = items[p["sku"]] = rng.choice([1, 1, 1, 2, 3])
            mass = int(p["grams"])
            deposit = int(p["pfand"])
            grams += mass * qty
            subtotal += int(p["cents"]) * qty
            pfand += deposit * qty
            if mass > 10000 or deposit >= 150:
                cases += qty
            else:
                category = p["category"]
                key = category if category in ("Kühlregal", "Haushalt") else "ambient"
                groups[key] = groups.get(key, 0) + mass * qty
        orders.append(
            dict(
                ref=f"S{seed}-{i}",
                arrival=hour * 3600 + rng.randrange(3600),
                age_seconds=0,
                lat=lat,
                lon=lon,
                zone=zone + 1,
                items=items,
                grams=grams,
                crates=cases + sum(ceil(g / 10000) for g in groups.values()),
                pfand_cents=pfand,
                total_cents=subtotal + pfand,
            )
        )
    return sorted(orders, key=lambda row: row["arrival"])


def experiment(days, count, seed, output=None):
    shifts = [baskets(seed + i, count) for i in range(days)]
    if output:
        with output.open("x", encoding="utf8") as f:
            for i, shift in enumerate(shifts):
                for order in shift:
                    print(json.dumps(dict(order, seed=seed + i)), file=f)
    results = []
    for factor, incidents in [
        (1, []),
        (1.4, [dict(kind="breakdown", van=0, at=10800, until=16200)]),
    ]:
        config = depot_config(factor)
        for policy in ("sequential", "adaptive"):
            runs = [
                replay(seed + i, policy, demand=shift, routing=config, incidents=incidents)
                for i, shift in enumerate(shifts)
            ]
            totals = {
                k: round(sum(r[k] for r in runs), 2)
                for k in (
                    "received",
                    "scheduled",
                    "rejected",
                    "unassigned",
                    "distance_km",
                    "cost_eur",
                )
            }
            results.append(
                dict(
                    policy=policy,
                    traffic_factor=factor,
                    incidents=incidents,
                    **totals,
                    coverage_pct=round(100 * totals["scheduled"] / totals["received"], 2),
                    utilization_pct=round(mean(r["utilization_pct"] for r in runs), 2),
                    cost_per_scheduled=round(totals["cost_eur"] / totals["scheduled"], 2)
                    if totals["scheduled"]
                    else None,
                    scheduled_by_day=[r["scheduled"] for r in runs],
                )
            )
    return dict(days=days, seed=seed, routing=depot_mode(), results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--orders", type=int, default=110)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    if min(args.days, args.orders) < 1:
        parser.error("Use positive day and order counts")
    print(json.dumps(experiment(args.days, args.orders, args.seed, args.export), indent=2))
