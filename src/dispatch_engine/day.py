"""Replay a synthetic shift with shared picker, bay and vehicle calendars."""

from random import Random
from .fleet import plan, receive


def replay(
    seed=42, policy="adaptive", count=110, vans=3, *, demand=None, routing=None, incidents=()
):
    rng = Random(seed)
    end = 10 * 3600
    config = dict(
        vans=vans,
        shift_end=end,
        pickers=2,
        bays=2,
        pick_setup=60,
        pick_rate=90,
        load_setup=60,
        load_rate=45,
    )
    config.update(routing or {}, incidents=incidents)
    if demand is None:
        stream = sorted([(rng.randrange(8 * 3600), i) for i in range(count)])
    else:
        count = len(demand)
        stream = sorted((o["arrival"], i) for i, o in enumerate(demand))
    rows, trips = [], []
    stock = 600
    cursor = 0
    for clock in range(0, end + 1, 600):
        while cursor < count and stream[cursor][0] <= clock:
            arrival, i = stream[cursor]
            item = (
                demand[i]
                if demand is not None
                else dict(
                    ref=f"D{i}",
                    crates=rng.randint(1, 6),
                    age_seconds=0,
                    lat=51.96 + rng.uniform(-0.02, 0.02),
                    lon=7.63 + rng.uniform(-0.03, 0.03),
                )
            )
            rows, stock = receive(rows, stock, arrival, config, [item])
            cursor += 1
        pending = sorted(
            [
                o
                for o in rows
                if o["decision"] == "accepted" and not o["trip_id"] and o["due"] > clock
            ],
            key=lambda o: o["due"],
        )[:30]
        if not pending:
            continue
        result = plan(pending, clock, config, trips, policy)
        index = {o["ref"]: o for o in pending}
        for t in result["routes"]:
            trips.append(t)
            for stop in t["stops"]:
                o = index[stop["ref"]]
                o["trip_id"] = len(trips)
                o["completion"] = stop["completion"]
    done = [o for o in rows if o.get("trip_id")]
    rejected = sum(o["decision"] == "rejected" for o in rows)
    distance = sum(t["distance_m"] for t in trips) / 1000
    occupied = sum(t["return_at"] - t["load_start"] for t in trips)
    cost = 20 * 10 * vans + 18 * 10 * 2 + distance * 0.35
    return dict(
        policy=policy,
        seed=seed,
        received=count,
        scheduled=len(done),
        rejected=rejected,
        unassigned=count - len(done) - rejected,
        stock_left=stock,
        trips=len(trips),
        utilization_pct=round(100 * occupied / (end * vans), 1),
        distance_km=round(distance, 2),
        cost_eur=round(cost, 2),
        cost_per_scheduled=round(cost / len(done), 2) if done else None,
        hourly=[
            dict(
                hour=h + 8,
                received=sum(h * 3600 <= o["accepted_at"] < (h + 1) * 3600 for o in rows),
                completed=sum(h * 3600 < o["completion"] <= (h + 1) * 3600 for o in done),
            )
            for h in range(10)
        ],
    )
