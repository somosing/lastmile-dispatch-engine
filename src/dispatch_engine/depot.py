"""Local role-based depot demo. Only synthetic stops, no personal data."""

from datetime import datetime, timedelta
from math import floor, ceil
from hashlib import sha256
from importlib.resources import files
from secrets import token_urlsafe
from typing import Literal
from uuid import uuid4, UUID
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBearer
from sqlalchemy import ForeignKey, String, select
from sqlalchemy.orm import Mapped, mapped_column
from pydantic import Field
from .storage import Base, Session, now
from .settlement import Cash, settle, records, Handover, counts
from .delivery import Input
from .fleet import plan
from .retry import STOPS, insert_retry, point_of
from .day import replay
from .order_store import read_orders, persist, OrderRow
from .order_queries import board_orders, history_numbers, delivery_stats, TERMINAL, HISTORY_SIZE
from fastapi import Query

router = APIRouter()


class Depot(Base):
    __tablename__ = "depots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    stock: Mapped[int]
    next_order: Mapped[int] = mapped_column(default=1001, server_default="1001")


class Account(Base):
    __tablename__ = "depot_accounts"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"))
    role: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))


def digest(key):
    return sha256(key.encode()).hexdigest()


def provision():
    keys = {}
    with Session.begin() as s:
        d = Depot(id=str(uuid4()), stock=180)
        s.add(d)
        s.flush()
        for role, n in [
            ("dispatch", 1),
            ("warehouse", 1),
            ("care", 1),
            ("driver", 3),
            ("customer", 4),
        ]:
            for i in range(n):
                name = f"{role}-{i + 1}"
                key = keys[name] = token_urlsafe(32)
                s.add(Account(digest=digest(key), depot=d.id, role=role, name=name))
    return keys


def user(auth=Depends(HTTPBearer())):
    from .identity import session_identity

    with Session.begin() as s:
        from .security import mode

        a = s.get(Account, digest(auth.credentials)) if mode() == "local" else None
        if a is None:
            a = session_identity(s, auth.credentials)
        if a is None:
            raise HTTPException(401, "Invalid or expired credential")
        return a


def require(a, role):
    if a.role != role:
        raise HTTPException(403, "Action unavailable for this role")


def visible(o, a):
    if a.role == "customer":
        return o["customer"] == a.name
    if a.role == "driver":
        return o.get("driver") == a.name
    return True


def record(o, state, a, stamp):
    o.update(state=state, version=o["version"] + 1)
    o["events"] = [*o["events"], dict(state=state, actor=a.name, at=stamp.isoformat())]


def serialize_orders(d, a, source):
    from sqlalchemy.orm import object_session

    handovers = (
        records(object_session(d), d.id, [o["ref"] for o in source])
        if a.role in ("warehouse", "dispatch")
        else {}
    )
    orders = []
    for o in source:
        if not visible(o, a):
            continue
        row = {k: v for k, v in o.items() if k not in ("key", "customer")}
        row["events"] = [{k:v for k,v in e.items() if k != "command_hash"} for e in row["events"]]
        row.pop("billing", None)
        if a.role not in ("customer", "dispatch"):
            row.pop("invoice", None)
        if a.role == "warehouse" and row.get("receipt"):
            row["receipt"] = True
        if a.role not in ("dispatch", "warehouse"):
            row.pop("picked", None)
            row["events"] = [e for e in row["events"] if "scan" not in e]
        if a.role not in ("dispatch", "warehouse", "driver"):
            for field in (
                "bay",
                "load_start",
                "depart",
                "planned_return",
                "vehicle",
                "vehicle_slots",
                "shift_end",
                "traffic_factor",
            ):
                row.pop(field, None)
        if a.role == "customer":
            row.pop("driver", None)
            row["events"] = [dict(state=e["state"], at=e["at"]) for e in row["events"]]
        if a.role != "customer" and not (a.role == "driver" and o["state"] == "assigned"):
            row.pop("address", None)
        if not (
            a.role == "dispatch" and o["state"] in ("accepted", "picking", "packed", "assigned")
        ) and not (a.role == "driver" and o["state"] == "assigned"):
            row.pop("point", None)
        if o["ref"] in handovers:
            row["handover"] = handovers[o["ref"]]
        if a.role in ("care", "driver"):
            row.pop("receipt", None)
        orders.append(row)
    return orders


def view(d, a):
    from sqlalchemy.orm import object_session
    from .grocery import Product

    source, cursor = board_orders(d, a)
    return dict(
        name=a.name,
        grocery=bool(
            object_session(d).scalar(select(Product.sku).where(Product.depot_id == d.id).limit(1))
        )
        if a.role == "customer"
        else False,
        role=a.role,
        orders=serialize_orders(d, a, source),
        history_before=cursor,
        stock=d.stock if a.role in ("warehouse", "dispatch") else None,
    )


@router.get("/v1/depot/history")
def history(
    before: int = Query(gt=0), limit: int = Query(default=50, ge=1, le=100), a=Depends(user)
):
    with Session() as s:
        d = s.get(Depot, a.depot)
        numbers = history_numbers(s, d.id, a, before=before, limit=limit + 1)
        page = numbers[:limit]
        source = read_orders(d, a, states=TERMINAL, before=before, limit=limit, newest=True)
        return dict(
            orders=serialize_orders(d, a, source),
            history_before=page[-1] if len(numbers) > limit else None,
        )


@router.get("/console", response_class=HTMLResponse)
def page():
    return files("dispatch_engine").joinpath("console.html").read_text()


@router.get("/v1/depot")
def board(a=Depends(user)):
    with Session() as s:
        return view(s.get(Depot, a.depot), a)


class Basket(Input):
    key: UUID
    crates: int = Field(ge=1, le=12)
    stop: int = Field(ge=1, le=5)


@router.post("/v1/depot/orders")
def order(body: Basket, a=Depends(user)):
    require(a, "customer")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        existing = s.scalar(
            select(OrderRow).where(
                OrderRow.depot == d.id, OrderRow.customer == a.name, OrderRow.key == str(body.key)
            )
        )
        if existing:
            if "items" in existing.details or (
                existing.details["crates"],
                existing.details["stop"],
            ) != (body.crates, body.stop):
                raise HTTPException(409, "Order key reused")
            return view(d, a)
        from .grocery import Product

        if s.scalar(select(Product.sku).where(Product.depot_id == d.id).limit(1)):
            raise HTTPException(409, "Use /shop for grocery orders")
        if d.stock < body.crates:
            raise HTTPException(409, "Insufficient crates")
        stamp = now()
        o = dict(
            ref=f"MS-{d.next_order}",
            key=str(body.key),
            customer=a.name,
            stop=body.stop,
            crates=body.crates,
            due=(stamp + timedelta(hours=2)).isoformat(),
            version=0,
            events=[],
        )
        from .identity import Identity

        if isinstance(a, Identity):
            from .admission import check_capacity

            check_capacity(d, o, stamp)
        record(o, "accepted", a, stamp)
        persist(d, [o])
        d.stock -= body.crates
        return view(d, a)


class Change(Input):
    command_id: UUID | None = None
    cash: Cash | None = None
    version: int
    action: Literal[
        "pick", "pack", "deliver", "absent", "retry", "later", "return", "restock", "cancel"
    ]


TRANSITIONS = {
    "pick": ("warehouse", "accepted", "picking"),
    "pack": ("warehouse", "picking", "packed"),
    "deliver": ("driver", "assigned", "delivered"),
    "absent": ("driver", "assigned", "absent"),
    "later": ("care", "absent", "assigned"),
    "return": ("care", "absent", "returning"),
    "restock": ("warehouse", "returning", "returned"),
    "retry": ("care", "absent", "assigned"),
    "cancel": ("customer", "accepted", "cancelled"),
}


@router.post("/v1/depot/orders/{ref}")
def change(ref: str, body: Change, a=Depends(user)):
    role, expected, state = TRANSITIONS[body.action]
    require(a, role)
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        target = read_orders(d, a, refs=[ref])
        o = target[0] if target else None
        if not o:
            raise HTTPException(404, "Order unavailable")
        fingerprint = None
        if body.command_id is not None:
            if role != "driver":
                raise HTTPException(422, "Driver command required")
            fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
            if 0 <= body.version < len(o["events"]):
                event = o["events"][body.version]
                if event.get("command_hash") == fingerprint and event["actor"] == a.name:
                    return view(d, a)
        if o["version"] != body.version or o["state"] != expected:
            raise HTTPException(409, "Order changed. Refresh.")
        rows = [o]
        if o.get("driver") and (role in ("driver", "care") or body.action == "restock"):
            from .order_queries import driver_work

            rows.extend(
                x
                for x in driver_work(d, o["driver"], latest=body.action in ("retry", "later"))
                if x["ref"] != ref
            )
        versions = {r["ref"]: r["version"] for r in rows}
        stamp = now()
        if body.action == "pack" and "items" in o:
            required = {i["sku"]: i["qty"] for i in o["items"]}
            if o.get("picked", {}) != required:
                raise HTTPException(409, "Verify every unit before packing")
        if role in ("driver", "care"):
            active = sorted(
                [x for x in rows if x.get("driver") == o["driver"] and x["state"] == "assigned"],
                key=lambda x: x["position"],
            )
            if (
                role == "driver"
                and o.get("ready_at")
                and datetime.fromisoformat(o["ready_at"]) > stamp
            ):
                raise HTTPException(409, "Wait for the confirmed customer availability time")
            if role == "driver" and active[0] is not o:
                raise HTTPException(409, "Finish the first assigned stop before continuing")
            if state == "assigned":
                # The last reported stop is the best location available without GPS.
                last = max(
                    (
                        x
                        for x in rows
                        if x.get("driver") == o["driver"]
                        and x["state"] in ("absent", "delivered", "returning", "returned")
                    ),
                    key=lambda x: max(
                        e["at"] for e in x["events"] if e["state"] in ("absent", "delivered")
                    ),
                )
                wait = 15 if body.action == "later" else 0
                o["ready_at"] = (stamp + timedelta(minutes=wait)).isoformat()
                from .routing import depot_config, RoutingError

                from .resources import origin_for, within_shift

                origin = origin_for(s, d, o["driver"], stamp, point_of(last))
                try:
                    result = insert_retry(
                        active,
                        o,
                        origin,
                        stamp,
                        wait,
                        depot_config(
                            o.get("traffic_factor", 1),
                            [origin, point_of(o), *[point_of(x) for x in active]],
                        ),
                    )
                except RoutingError as exc:
                    raise HTTPException(503, str(exc)) from exc
                if not result or not within_shift(o, result[0]):
                    raise HTTPException(409, "Retry would miss a deadline. Arrange a depot return.")
                for pos, (job, eta) in enumerate(result[2], 1):
                    if "initial_eta" not in job:
                        job["initial_eta"] = job["eta"]
                    job.update(position=pos, eta=eta, planned_return=result[0].isoformat())
                    if job is not o:
                        record(job, "assigned", a, stamp)
            if state in ("absent", "returning"):
                if "initial_eta" not in o:
                    o["initial_eta"] = o["eta"]
                o.pop("eta", None)
        if state == "delivered" and o.get("payment") == "cash":
            from .settlement import invoice

            settle(d, o, body.cash, stamp)
            if o.get("billing"):
                o["invoice"] = invoice(o, o["billing"])
        elif body.cash is not None:
            raise HTTPException(422, "Unexpected payment")
        if state == "returned" and any(
            x.get("driver") == o["driver"] and x["state"] in ("assigned", "absent") for x in rows
        ):
            raise HTTPException(409, "Resolve remaining stops before confirming physical return")
        if state in ("cancelled", "returned"):
            if "items" in o:
                from .grocery import restore

                restore(s, d, o, a, state)
            else:
                d.stock += o["crates"]
        record(o, state, a, stamp)
        if fingerprint:
            o["events"][-1]["command_hash"] = fingerprint
        persist(d, [r for r in rows if r["version"] != versions[r["ref"]]])
        if o.get("driver") and not any(
            x.get("driver") == o["driver"] and x["state"] in ("assigned", "absent", "returning")
            for x in rows
        ):
            from sqlalchemy import delete
            from .tracking import Position

            s.execute(
                delete(Position).where(Position.depot == a.depot, Position.driver == o["driver"])
            )
        return view(d, a)


class PlanOptions(Input):
    traffic_factor: float = Field(default=1, ge=1, le=3, allow_inf_nan=False)


@router.post("/v1/depot/dispatch")
def assign(a=Depends(user), options: PlanOptions | None = None):
    require(a, "dispatch")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        stamp = now()
        rows = {o["ref"]: dict(o) for o in read_orders(d, active=True)}
        jobs = []
        for o in rows.values():
            if o["state"] == "packed":
                lat, lon = point_of(o)
                jobs.append(
                    dict(
                        ref=o["ref"],
                        lat=lat,
                        lon=lon,
                        grams=o.get("grams", o["crates"] * 20000),
                        crates=o["crates"],
                        decision="accepted",
                        pick=dict(end=0),
                        due=int((datetime.fromisoformat(o["due"]) - stamp).total_seconds()),
                    )
                )
        busy = {
            o["driver"] for o in rows.values() if o["state"] in ("assigned", "absent", "returning")
        }
        from .resources import available

        free = available(s, d, rows.values(), stamp)
        if not free or not jobs:
            raise HTTPException(409, "Need a free driver and packed orders")
        from .routing import depot_config, RoutingError

        factor = options.traffic_factor if options else 1.0
        try:
            config = dict(
                vans=len(free),
                fleet=free,
                bays=2,
                shift_end=10800,
                load_setup=60,
                load_rate=45,
                **depot_config(factor, [(j["lat"], j["lon"]) for j in jobs]),
            )
        except RoutingError as exc:
            raise HTTPException(503, str(exc)) from exc
        # A booking is copied to each loaded order. Deduplicate by bay and interval.
        config["booked_bays"] = {
            (
                o["bay"],
                floor((datetime.fromisoformat(o["load_start"]) - stamp).total_seconds()),
                ceil((datetime.fromisoformat(o["depart"]) - stamp).total_seconds()),
            )
            for o in rows.values()
            if o.get("driver") in busy
            and "bay" in o
            and o["state"] in ("assigned", "absent", "returning")
            and datetime.fromisoformat(o["depart"]) > stamp
        }
        pending = sorted((j for j in jobs if j["due"] > 0), key=lambda j: j["due"])
        result = plan(pending[:30], 0, config, [])
        if not result["routes"]:
            raise HTTPException(409, "No feasible route. Check the original deadlines.")
        for route in result["routes"]:
            for i, stop in enumerate(route["stops"], 1):
                o = rows[stop["ref"]]
                o.update(
                    driver=free[route["van"]]["driver"],
                    vehicle=free[route["van"]].get("vehicle"),
                    vehicle_slots=free[route["van"]]["slots"],
                    shift_end=free[route["van"]].get("end"),
                    planned_return=(stamp + timedelta(seconds=route["return_at"])).isoformat(),
                    traffic_factor=factor,
                    bay=route["bay"],
                    load_start=(stamp + timedelta(seconds=route["load_start"])).isoformat(),
                    depart=(stamp + timedelta(seconds=route["depart"])).isoformat(),
                    position=i,
                    eta=(stamp + timedelta(seconds=stop["arrival"])).isoformat(),
                )
                record(o, "assigned", a, stamp)
        persist(d, [rows[stop["ref"]] for route in result["routes"] for stop in route["stops"]])
        if any(
            o.get("items") and o["state"] in ("accepted", "picking", "packed")
            for o in rows.values()
        ):
            from .admission import check_capacity

            try:
                check_capacity(d, None, stamp, max(factor, 1.25))
            except HTTPException as exc:
                if exc.status_code == 409:
                    raise HTTPException(
                        409,
                        "This dispatch would strand pending orders. Finish picking or add capacity.",
                    ) from exc
                raise
        return view(d, a)


@router.get("/v1/depot/day")
def day(seed: int = 42, vans: int = 3, a=Depends(user)):
    require(a, "dispatch")
    if not 1 <= vans <= 6:
        raise HTTPException(422, "Choose 1–6 vans")
    return [replay(seed, p, vans=vans) for p in ("sequential", "adaptive")]


@router.get("/v1/depot/overview")
def overview(a=Depends(user)):
    require(a, "dispatch")
    from .warehouse import DEPOT
    from .identity import Organisation, active_drivers, Identity
    from .tracking import positions
    from .routing import depot_mode, RoutingError

    try:
        mode = depot_mode()
    except RoutingError as exc:
        raise HTTPException(503, str(exc)) from exc

    with Session() as s:
        d = s.get(Depot, a.depot)
        org = s.get(Organisation, a.depot)
        from .resources import available, settings

        return dict(
            board=view(d, a),
            delivery_stats=delivery_stats(s, d.id),
            free=available(s, d, read_orders(d, active=True), now()),
            scheduled=settings(s, d)["scheduled"],
            depot=DEPOT,
            stops=STOPS,
            drivers=active_drivers(s, a.depot),
            organisation=org.name if org else "Münster demo",
            can_manage=isinstance(a, Identity) and a.admin,
            positions=positions(s, a.depot),
            routing_mode=mode,
        )


@router.get("/ops", include_in_schema=False)
def operations_workspace():
    from fastapi.responses import FileResponse
    from pathlib import Path

    return FileResponse(Path(__file__).parent / "ops_dist" / "index.html")


@router.get("/driver", include_in_schema=False)
def driver_workspace():
    from fastapi.responses import FileResponse
    from pathlib import Path

    return FileResponse(Path(__file__).parent / "ops_dist" / "index.html")


@router.get("/v1/depot/routes/{driver}/geometry")
def route_geometry(driver: str, a=Depends(user)):
    require(a, "dispatch")
    from .routing import depot_mode, road_geometry, RoutingError
    from .warehouse import DEPOT

    try:
        if depot_mode() != "osrm":
            raise HTTPException(409, "Enable OSRM to load road geometry")
        with Session() as s:
            d = s.get(Depot, a.depot)
            rows = sorted(
                (
                    o
                    for o in read_orders(d, active=True)
                    if o.get("driver") == driver and o["state"] == "assigned"
                ),
                key=lambda o: o["position"],
            )
            if not rows:
                raise HTTPException(404, "No assigned stops for this driver")
            from .resources import origin_for

            points = [origin_for(s, d, driver, now(), DEPOT), *(point_of(o) for o in rows)]
        return dict(points=road_geometry(points))
    except RoutingError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/v1/depot/orders/{ref}/handover")
def handover(ref: str, body: Cash, a=Depends(user)):
    require(a, "warehouse")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        row = s.get(OrderRow, (d.id, ref))
        if not row or not row.details.get("receipt"):
            raise HTTPException(404, "No settled delivery")
        if s.get(Handover, (d.id, ref)):
            raise HTTPException(409, "Handover already recorded")
        receipt = row.details["receipt"]
        actual = counts(body)
        expected = {x["sku"]: x["qty"] for x in receipt["empties"]}
        if set(actual) - {i["sku"] for i in row.details["items"] if i["pfand"]} or body.cents < 0:
            raise HTTPException(422, "Check cash and pack codes")
        delta = body.cents - receipt["cents"]
        record = dict(
            actor=a.name,
            at=now().isoformat(),
            cents=body.cents,
            empties=actual,
            variance=delta,
            matched=delta == 0 and actual == expected,
        )
        s.add(Handover(depot=d.id, ref=ref, record=record))
        row.handover_pending = False
        row.handover_disputed = not record["matched"]
        return record


@router.post("/v1/depot/routes/{driver}/replan")
def replan(driver: str, options: PlanOptions, a=Depends(user)):
    """Keep the next stop fixed and search single relocations on the remaining route."""
    from .resources import origin_for, within_shift
    from .routing import depot_config, RoutingError
    from .retry import itinerary
    from .fleet import travel

    require(a, "dispatch")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        stamp = now()
        jobs = sorted(
            [
                x
                for x in read_orders(d, active=True)
                if x.get("driver") == driver and x["state"] == "assigned"
            ],
            key=lambda x: x["position"],
        )
        if not jobs:
            raise HTTPException(409, "No assigned stops")
        point = origin_for(s, d, driver, stamp, None)
        if point is None:
            raise HTTPException(409, "Need a recent local GPS fix within 100 m accuracy")
        start = max(stamp, datetime.fromisoformat(jobs[0]["depart"]))
        try:
            legs = travel(depot_config(options.traffic_factor, [point, *map(point_of, jobs)]))

            def candidates():
                yield jobs
                for i in range(1, len(jobs)):
                    rest = jobs[:i] + jobs[i + 1 :]
                    for j in range(1, len(jobs)):
                        if i != j:
                            yield rest[:j] + [jobs[i]] + rest[j:]

            results = (itinerary(seq, None, point, start, 0, legs) for seq in candidates())
            best = min(
                (r for r in results if r and within_shift(jobs[0], r[0])),
                key=lambda r: r[:2],
                default=None,
            )
        except RoutingError as exc:
            raise HTTPException(503, str(exc)) from exc
        if not best:
            raise HTTPException(409, "No feasible update. Review deadlines and remaining shift.")
        for pos, (job, eta) in enumerate(best[2], 1):
            job.setdefault("initial_eta", job["eta"])
            job.update(
                eta=eta,
                position=pos,
                traffic_factor=options.traffic_factor,
                planned_return=best[0].isoformat(),
            )
            record(job, "assigned", a, stamp)
        persist(d, jobs)
        return dict(stops=len(jobs), distance_m=best[1], planned_return=best[0].isoformat())


class Resolution(Input):
    reason: str = Field(min_length=10, max_length=500)


@router.post("/v1/depot/orders/{ref}/resolve-handover")
def resolve_handover(ref: str, body: Resolution, a=Depends(user)):
    require(a, "dispatch")
    with Session.begin() as s:
        d = s.get(Depot, a.depot, with_for_update=True)
        row = s.get(OrderRow, (d.id, ref))
        handover = s.get(Handover, (d.id, ref))
        if not row or not handover:
            raise HTTPException(404, "Handover unavailable")
        if not row.handover_disputed:
            raise HTTPException(409, "No unresolved discrepancy")
        if not body.reason.strip() or len(body.reason.strip()) < 10:
            raise HTTPException(422, "Provide a reason of at least 10 characters")
        handover.record = dict(
            handover.record,
            resolution=dict(actor=a.name, at=now().isoformat(), reason=body.reason.strip()),
        )
        row.handover_disputed = False
        return handover.record
