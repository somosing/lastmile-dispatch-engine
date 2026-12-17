"""Deterministic fleet insertion with shared loading bays and a simulated clock."""

from math import ceil

from .recovery import distance_m
from .warehouse import DEPOT, PROMISE, SERVICE, earliest_slot


def receive(orders, available, clock, config, incoming):
    """Reserve stock and picker time. Loading is assigned to vans during planning."""
    picks = [[] for _ in range(config["pickers"])]
    for order in orders:
        if order["decision"] == "accepted":
            p = order["pick"]
            picks[p["resource"]].append((p["start"], p["end"]))
    result = list(orders)
    for item in incoming:
        pick = earliest_slot(
            picks, clock, config["pick_setup"] + item["crates"] * config["pick_rate"]
        )
        due = clock - item["age_seconds"] + PROMISE
        direct = (
            ceil(
                distance_m(DEPOT, (item["lat"], item["lon"]), 1.35)
                * 3.6
                / config.get("speed_kmh", 25)
            )
            + SERVICE
        )
        earliest_load_end = (
            pick["end"] + config["load_setup"] + item["crates"] * config["load_rate"]
        )
        reason = None
        if item["crates"] > 20:
            reason = "Exceeds van capacity"
        elif item["crates"] > available:
            reason = "Insufficient stock"
        elif earliest_load_end + direct > due:
            reason = "Direct trip cannot meet promise"
        row = dict(item, accepted_at=clock - item["age_seconds"], due=due, received_at=clock)
        if reason:
            row.update(decision="rejected", reason=reason)
        else:
            available -= item["crates"]
            picks[pick["resource"]].append((pick["start"], pick["end"]))
            row.update(decision="accepted", pick=pick, trip_id=None)
        result.append(row)
    return result, available


def free_loading(ready, load_seconds, tour_seconds, bays, vans):
    """Find a bay and a continuous van interval covering loading and the tour."""
    choices = []
    for bay, intervals in enumerate(bays):
        start = ready
        while True:
            conflicts = [
                end for left, end in intervals if start < end and start + load_seconds > left
            ]
            conflicts += [
                end
                for left, end in vans
                if start < end and start + load_seconds + tour_seconds > left
            ]
            if not conflicts:
                break
            start = max(conflicts)
        choices.append((start, bay))
    return min(choices)


def schedule(sequences, orders, clock, config, reserved, legs):
    """Validate all routes together. Return None if any constraint fails."""
    bays = [[] for _ in range(config["bays"])]
    vans = [[] for _ in range(config["vans"])]
    for event in config.get("incidents", []):
        if event["kind"] == "breakdown":
            vans[event["van"]].append((event["at"], event["until"]))
    for bay, start, end in config.get("booked_bays", []):
        bays[bay].append((start, end))
    for trip in reserved:
        bays[trip["bay"]].append((trip["load_start"], trip["depart"]))
        vans[trip["van"]].append((trip["load_start"], trip["return_at"]))
    routes = []
    active = [(v, seq) for v, seq in enumerate(sequences) if seq]
    # Give the van carrying the most urgent order first access to the bay.
    active.sort(key=lambda pair: (min(orders[r]["due"] for r in pair[1]), pair[0]))
    for van, seq in active:
        vehicle = config.get("fleet", [])[van] if config.get("fleet") else {}
        if (
            sum(
                orders[r]["grams"] if "grams" in orders[r] else orders[r]["crates"] * 20000
                for r in seq
            )
            > vehicle.get("payload_kg", 400) * 1000
        ):
            return None
        if sum(orders[r]["crates"] for r in seq) > vehicle.get("slots", 20):
            return None
        ready = max(clock, *(orders[r]["pick"]["end"] for r in seq))
        load = config["load_setup"] + sum(orders[r]["crates"] for r in seq) * config["load_rate"]
        point = DEPOT
        distance = tour = 0
        for ref in seq:
            dest = (orders[ref]["lat"], orders[ref]["lon"])
            metres, seconds = legs(point, dest)
            distance += metres
            tour += seconds + SERVICE
            point = dest
        metres, seconds = legs(point, DEPOT)
        distance += metres
        tour += seconds
        start, bay = free_loading(ready, load, tour, bays, vans[van])
        depart = start + load
        returned = depart + tour
        if returned > vehicle.get("seconds", config["shift_end"]):
            return None
        point, at, stops = DEPOT, depart, []
        for ref in seq:
            order = orders[ref]
            dest = (order["lat"], order["lon"])
            at += legs(point, dest)[1]
            if at + SERVICE > order["due"]:
                return None
            stops.append(dict(ref=ref, arrival=at, completion=at + SERVICE))
            at += SERVICE
            point = dest
        bays[bay].append((start, depart))
        vans[van].append((start, returned))
        routes.append(
            dict(
                van=van,
                bay=bay,
                load_start=start,
                depart=depart,
                return_at=returned,
                distance_m=distance,
                stops=stops,
            )
        )
    return sorted(routes, key=lambda r: (r["depart"], r["van"]))


def plan(rows, clock, config, reserved, policy="adaptive"):
    """Build a feasible plan using insertion or a first-fit append baseline."""
    if policy == "adaptive":
        baseline = plan(rows, clock, config, reserved, "sequential")
        insertion = plan(rows, clock, config, reserved, "insertion")
        best = min(
            (baseline, insertion),
            key=lambda r: (-r["planned_orders"], r["distance_m"], len(r["routes"])),
        )
        return dict(best, policy="adaptive", selected_policy=best["policy"])
    if policy not in ("insertion", "sequential"):
        raise ValueError("Unknown policy")
    pending = [o for o in rows if o["decision"] == "accepted" and not o.get("trip_id")]
    if len(pending) > 30:
        raise ValueError("At most 30 unassigned orders per plan")
    orders = {o["ref"]: o for o in pending}
    legs = travel(config)
    sequences = [[] for _ in range(config["vans"])]
    candidates = (
        sorted(pending, key=lambda o: (o["due"], o["ref"])) if policy == "insertion" else pending
    )
    unassigned = []
    for order in candidates:
        ref = order["ref"]
        best = None
        for van, seq in enumerate(sequences):
            positions = range(len(seq) + 1) if policy == "insertion" else [len(seq)]
            for pos in positions:
                trial = [list(s) for s in sequences]
                trial[van].insert(pos, ref)
                routes = schedule(trial, orders, clock, config, reserved, legs)
                if routes is None:
                    continue
                score = (
                    sum(r["distance_m"] for r in routes),
                    len(routes),
                    max(r["return_at"] for r in routes),
                    van,
                    pos,
                )
                if best is None or score < best[0]:
                    best = score, trial
                if policy == "sequential":
                    break
            if best and policy == "sequential":
                break
        if best:
            sequences = best[1]
        else:
            unassigned.append(ref)
    routes = schedule(sequences, orders, clock, config, reserved, legs)
    return dict(
        routes=routes,
        unassigned=unassigned,
        policy=policy,
        planned_orders=sum(len(r["stops"]) for r in routes),
        distance_m=sum(r["distance_m"] for r in routes),
    )


def travel(config):
    cache = {}

    def legs(a, b):
        if "leg_matrix" in config:
            from .routing import RoutingError

            try:
                return config["leg_matrix"][a, b]
            except KeyError as exc:
                raise RoutingError("Missing road leg in planning matrix") from exc
        if (a, b) not in cache:
            distance = distance_m(a, b, 1.35)
            cache[a, b] = distance, round(distance * 3.6 / config.get("speed_kmh", 25))
        return cache[a, b]

    return legs


def recover(rows, trips, clock, config, kind, van, minutes, speed):
    """Replan only published loads still in the depot before loading starts."""
    movable = [t for t in trips if t["status"] == "planned" and t["load_start"] > clock]
    fixed = [t for t in trips if t not in movable]
    if not movable:
        raise ValueError("No trips waiting to load")
    event = dict(kind=kind, at=clock)
    updated = dict(config)
    if kind == "breakdown":
        if not 0 <= van < config["vans"] or not any(t["van"] == van for t in movable):
            raise ValueError("Choose a van with a pending load")
        if any(t["van"] == van and t["return_at"] > clock for t in fixed):
            raise ValueError("Van already loading or travelling")
        event.update(van=van, until=clock + 60 * minutes)
    else:
        event["speed_kmh"] = updated["speed_kmh"] = speed
    updated["incidents"] = [*config.get("incidents", []), event]
    ids = {t["id"] for t in movable}
    affected = [dict(o, trip_id=None) for o in rows if o.get("trip_id") in ids]
    if len(affected) > 30:
        raise ValueError("Recovery supports up to 30 assigned orders")
    by_ref = {o["ref"]: o for o in affected}
    # Keep each original van and stop sequence. Never send an infeasible tour.
    baseline = []
    legs = travel(updated)
    for t in sorted(movable, key=lambda t: t["load_start"]):
        seqs = [[] for _ in range(config["vans"])]
        retained = []
        for stop in t["stops"]:
            seqs[t["van"]].append(stop["ref"])
            candidate = schedule(seqs, by_ref, clock, updated, fixed + baseline, legs)
            if candidate:
                retained = candidate
            else:
                seqs[t["van"]].pop()
        baseline.extend(retained)
    covered = {s["ref"] for t in baseline for s in t["stops"]}
    missing = [o for o in affected if o["ref"] not in covered]
    # Keep all still-feasible tours and try to salvage the other orders separately.
    extra = plan(missing, clock, updated, fixed + baseline)
    rebuilt = plan(affected, clock, updated, fixed)

    def score(routes):
        return (
            -sum(len(r["stops"]) for r in routes),
            sum(r["distance_m"] for r in routes),
            sum(r["return_at"] for r in routes),
        )

    routes = min([baseline + extra["routes"], rebuilt["routes"]], key=score)
    old = {s["ref"]: t["van"] for t in movable for s in t["stops"]}
    new = {s["ref"]: t["van"] for t in routes for s in t["stops"]}
    report = dict(
        affected=len(affected),
        baseline=len(covered),
        planned=len(new),
        reassigned=sorted(ref for ref in new if new[ref] != old[ref]),
        unassigned=sorted(set(old) - set(new)),
        routes=routes,
    )
    event.update(previous=movable, report=report)
    return report, updated, fixed
