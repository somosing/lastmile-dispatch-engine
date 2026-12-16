"""Deterministic warehouse scheduling on a simulated clock."""

from math import ceil

from .recovery import distance_m

DEPOT = (51.960, 7.630)
PROMISE = 7200
SERVICE = 120


def earliest_slot(calendars, ready, duration):
    """Find the first free interval on any resource. Intervals are half-open."""
    choices = []
    for resource, intervals in enumerate(calendars):
        start = ready
        for left, right in sorted(intervals):
            if start + duration <= left:
                break
            if start < right:
                start = right
        choices.append((start + duration, start, resource))
    end, start, resource = min(choices)
    return dict(resource=resource, start=start, end=end)


def direct_seconds(lat, lon):
    return ceil(distance_m(DEPOT, (lat, lon), 1.35) * 3.6 / 25) + SERVICE


def admit(orders, available, clock, config, incoming, policy="deadline"):
    """Reserve stock and nonoverlapping pick and bay slots for each feasible order.

    Existing reservations stay fixed. All incoming orders become available at clock.
    The travel check covers a direct trip to one customer.
    """
    if policy not in ("fifo", "deadline"):
        raise ValueError("Unknown scheduling policy")
    picks = [[] for _ in range(config["pickers"])]
    bays = [[] for _ in range(config["bays"])]
    for order in orders:
        if order["decision"] == "accepted":
            for key, calendars in (("pick", picks), ("load", bays)):
                slot = order[key]
                calendars[slot["resource"]].append((slot["start"], slot["end"]))
    result = list(orders)
    candidates = list(incoming)
    if policy == "deadline":
        candidates.sort(key=lambda o: PROMISE - o["age_seconds"])
    for item in candidates:
        due = clock - item["age_seconds"] + PROMISE
        order = dict(item, accepted_at=clock - item["age_seconds"], due=due, received_at=clock)
        pick = earliest_slot(
            picks, clock, config["pick_setup"] + item["crates"] * config["pick_rate"]
        )
        load = earliest_slot(
            bays, pick["end"], config["load_setup"] + item["crates"] * config["load_rate"]
        )
        travel = direct_seconds(item["lat"], item["lon"])
        reason = None
        if item["crates"] > 20:
            reason = "Exceeds van capacity"
        elif item["crates"] > available:
            reason = "Insufficient stock"
        elif load["end"] + travel > due:
            reason = "Cannot meet promise with available resources"
        if reason:
            order.update(decision="rejected", reason=reason)
        else:
            available -= item["crates"]
            picks[pick["resource"]].append((pick["start"], pick["end"]))
            bays[load["resource"]].append((load["start"], load["end"]))
            order.update(
                decision="accepted", pick=pick, load=load, direct_completion=load["end"] + travel
            )
        result.append(order)
    return result, available


def stage(order, clock):
    if order["decision"] == "rejected":
        return "rejected"
    if order["decision"] == "cancelled":
        return "cancelled"
    if order.get("wave_id"):
        return "dispatched"
    if clock >= order["load"]["end"]:
        return "loaded"
    if clock >= order["load"]["start"]:
        return "loading"
    if clock >= order["pick"]["end"]:
        return "waiting for bay"
    if clock >= order["pick"]["start"]:
        return "picking"
    return "queued"
