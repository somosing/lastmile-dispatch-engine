"""Paired recovery policies after one failed stop on a feasible 120-minute route."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from random import Random
from dispatch_engine.recovery import RecoveryStop, distance_m, evaluate_sequence, recovery_options


def experiment(n=1000, seed=42):
    rng = Random(seed)
    depot = (51.96, 7.63)
    start = datetime(2026, 1, 1, 23, tzinfo=timezone.utc)
    shift = start + timedelta(minutes=120)
    append = insert = eligible = append_m = insert_m = 0
    for _ in range(n):
        pending = []
        for i in range(rng.randint(6, 12)):
            accepted = start - timedelta(minutes=rng.randint(15, 60))
            pending.append(
                RecoveryStop(
                    str(i),
                    51.96 + rng.uniform(-0.03, 0.03),
                    7.63 + rng.uniform(-0.05, 0.05),
                    accepted,
                    accepted + timedelta(minutes=120),
                    120,
                )
            )
        point = depot
        route = []
        while pending:
            stop = min(pending, key=lambda s: distance_m(point, (s.lat, s.lon), 1.35))
            pending.remove(stop)
            route.append(stop)
            point = (stop.lat, stop.lon)
        original = evaluate_sequence(route, depot, depot, start, shift, 25, 1.35)
        if not original["feasible"]:
            continue
        eligible += 1
        idx = rng.randrange(len(route) - 1)
        failed = route[idx]
        clock = original["schedule"][idx]["completion_at"]
        retry = replace(failed, earliest=clock + timedelta(minutes=rng.randint(5, 25)))
        plans = recovery_options(
            route[idx + 1 :], retry, (failed.lat, failed.lon), depot, clock, shift, 25, 1.35
        )
        a, b = plans["append_baseline"], plans["recommended"]
        if b:
            insert += 1
        if a["feasible"]:
            assert b and b["distance_m"] <= a["distance_m"]
            append += 1
            append_m += a["distance_m"]
            insert_m += b["distance_m"]
    return dict(
        seed=seed,
        generated=n,
        originally_infeasible=n - eligible,
        eligible=eligible,
        append_feasible=append,
        insertion_feasible=insert,
        additional_feasible=insert - append,
        neither_feasible=eligible - insert,
        paired_append_m=append_m,
        paired_insertion_m=insert_m,
        paired_reduction_pct=round(100 * (1 - insert_m / append_m), 2) if append_m else None,
    )


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
