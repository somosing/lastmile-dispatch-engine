"""Conservative single-wave admission test for organisation orders."""

from datetime import datetime
from math import floor

from fastapi import HTTPException
from sqlalchemy.orm import object_session

from .identity import active_drivers
from .fleet import plan
from .order_store import read_orders
from .retry import STOPS
from .routing import depot_config, RoutingError


def check_capacity(depot, candidate, stamp):
    active = read_orders(depot, active=True)
    busy = {o["driver"] for o in active if o.get("driver")}
    free = set(active_drivers(object_session(depot), depot.id)) - busy
    pending = [o for o in active if o["state"] in ("accepted", "picking", "packed")] + [
        dict(candidate, state="accepted")
    ]
    if not free or len(pending) > 30 or sum(o["crates"] for o in pending) > 20 * len(free):
        raise HTTPException(409, "No free van capacity for a two-hour delivery")
    # Use one serial picker and budget 2 minutes setup plus 45 seconds per crate.
    jobs = []
    ready = 0
    for o in sorted(pending, key=lambda r: datetime.fromisoformat(r["due"])):
        if o["state"] != "packed":
            ready += 120 + 45 * o["crates"]
        lat, lon = STOPS[o["stop"] - 1]
        jobs.append(
            dict(
                ref=o["ref"],
                lat=lat,
                lon=lon,
                crates=o["crates"],
                decision="accepted",
                pick=dict(end=ready if o["state"] != "packed" else 0),
                due=floor((datetime.fromisoformat(o["due"]) - stamp).total_seconds()),
            )
        )
    try:
        config = dict(
            vans=len(free),
            bays=2,
            shift_end=10800,
            load_setup=60,
            load_rate=45,
            **depot_config(1.25),
        )
    except RoutingError as exc:
        raise HTTPException(503, "Cannot verify travel times for checkout") from exc
    # Existing trips own their bays until departure.
    from math import ceil

    config["booked_bays"] = {
        (
            o["bay"],
            floor((datetime.fromisoformat(o["load_start"]) - stamp).total_seconds()),
            ceil((datetime.fromisoformat(o["depart"]) - stamp).total_seconds()),
        )
        for o in active
        if "bay" in o and datetime.fromisoformat(o["depart"]) > stamp
    }
    if plan(jobs, 0, config, [])["planned_orders"] != len(jobs):
        raise HTTPException(409, "Cannot fit this order and existing promises within two hours")
