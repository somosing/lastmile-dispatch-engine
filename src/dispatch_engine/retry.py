"""Insert a retry into the remaining itinerary of the van holding the goods."""

from datetime import datetime, timedelta
from .fleet import travel
from .warehouse import DEPOT, SERVICE

STOPS = [(51.965, 7.636), (51.973, 7.65), (51.957, 7.666), (51.948, 7.619), (51.953, 7.64)]


def point_of(order):
    return tuple(order["point"]) if order.get("point") else STOPS[order["stop"] - 1]


def itinerary(sequence, target, origin, stamp, wait, legs=None):
    legs = legs or travel({})
    point = STOPS[origin - 1] if isinstance(origin, int) else origin
    at = stamp
    distance = 0
    stops = []
    for order in sequence:
        dest = point_of(order)
        metres, seconds = legs(point, dest)
        distance += metres
        at += timedelta(seconds=seconds)
        if order is target:
            at = max(at, stamp + timedelta(minutes=wait))
        if order.get("ready_at"):
            at = max(at, datetime.fromisoformat(order["ready_at"]))
        done = at + timedelta(seconds=SERVICE)
        if done > datetime.fromisoformat(order["due"]):
            return None
        stops.append((order, at.isoformat()))
        point, at = dest, done
    metres, seconds = legs(point, DEPOT)
    return at + timedelta(seconds=seconds), distance + metres, stops


def insert_retry(remaining, target, origin, stamp, wait, config=None):
    legs = travel(config or {})
    options = (
        itinerary(remaining[:i] + [target] + remaining[i:], target, origin, stamp, wait, legs)
        for i in range(len(remaining) + 1)
    )
    return min((x for x in options if x), key=lambda x: x[:2], default=None)
