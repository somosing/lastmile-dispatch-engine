"""Conservative single-wave admission test for organisation orders."""

from datetime import datetime
from math import floor

from fastapi import HTTPException
from sqlalchemy.orm import object_session

from .resources import available
from .fleet import plan
from .order_store import read_orders
from .retry import point_of
from .routing import depot_config, RoutingError


def check_capacity(depot, candidate, stamp, factor=1.25):
    active = read_orders(depot, active=True)
    free = available(object_session(depot), depot, active, stamp)
    pending = [o for o in active if o["state"] in ("accepted", "picking", "packed")]
    if candidate is not None:
        pending.append(dict(candidate, state="accepted"))
    if not pending:
        return
    if (
        not free
        or len(pending) > 30
        or sum(o["crates"] for o in pending) > sum(v["slots"] for v in free)
    ):
        raise HTTPException(409, "No free van capacity for a two-hour delivery")
    # Use one serial picker and budget 2 minutes setup plus 45 seconds per crate.
    jobs = []
    ready = 0
    for o in sorted(pending, key=lambda r: datetime.fromisoformat(r["due"])):
        if o["state"] != "packed":
            ready += 120 + 45 * o["crates"]
        lat, lon = point_of(o)
        jobs.append(
            dict(
                ref=o["ref"],
                lat=lat,
                lon=lon,
                grams=o.get("grams", o["crates"] * 20000),
                crates=o["crates"],
                decision="accepted",
                pick=dict(end=ready if o["state"] != "packed" else 0),
                due=floor((datetime.fromisoformat(o["due"]) - stamp).total_seconds()),
            )
        )
    try:
        config = dict(
            vans=len(free),
            fleet=free,
            bays=2,
            shift_end=10800,
            load_setup=60,
            load_rate=45,
            **(
                depot_config(factor, [point_of(o) for o in pending])
                if any(o.get("point") for o in pending)
                else depot_config(factor)
            ),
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
