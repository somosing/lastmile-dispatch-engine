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
from .delivery import Input
from .fleet import plan
from .retry import STOPS, insert_retry
from .day import replay
from .order_store import read_orders, persist, OrderRow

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


def view(d, a):
    orders = []
    for o in read_orders(d, a):
        if not visible(o, a):
            continue
        row = {k: v for k, v in o.items() if k not in ("key", "customer")}
        if a.role not in ("dispatch", "warehouse"):
            row.pop("picked", None)
            row["events"] = [e for e in o["events"] if "scan" not in e]
        if a.role not in ("dispatch", "warehouse", "driver"):
            for field in ("bay", "load_start", "depart"):
                row.pop(field, None)
        if a.role == "customer":
            row.pop("driver", None)
            row["events"] = [dict(state=e["state"], at=e["at"]) for e in row["events"]]
        if a.role != "customer" and not (a.role == "driver" and o["state"] == "assigned"):
            row.pop("address", None)
        orders.append(row)
    return dict(
        name=a.name,
        role=a.role,
        orders=orders,
        stock=d.stock if a.role in ("warehouse", "dispatch") else None,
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
        rows = read_orders(d)
        versions = {r["ref"]: r["version"] for r in rows}
        o = next((x for x in rows if x["ref"] == ref and visible(x, a)), None)
        if not o:
            raise HTTPException(404, "Order unavailable")
        if o["version"] != body.version or o["state"] != expected:
            raise HTTPException(409, "Order changed. Refresh.")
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

                try:
                    result = insert_retry(
                        active,
                        o,
                        last["stop"],
                        stamp,
                        wait,
                        depot_config(o.get("traffic_factor", 1)),
                    )
                except RoutingError as exc:
                    raise HTTPException(503, str(exc)) from exc
                if not result:
                    raise HTTPException(409, "Retry would miss a deadline. Arrange a depot return.")
                for pos, (job, eta) in enumerate(result[2], 1):
                    if "initial_eta" not in job:
                        job["initial_eta"] = job["eta"]
                    job.update(position=pos, eta=eta)
                    if job is not o:
                        record(job, "assigned", a, stamp)
            if state in ("absent", "returning"):
                if "initial_eta" not in o:
                    o["initial_eta"] = o["eta"]
                o.pop("eta", None)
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
                lat, lon = STOPS[o["stop"] - 1]
                jobs.append(
                    dict(
                        ref=o["ref"],
                        lat=lat,
                        lon=lon,
                        crates=o["crates"],
                        decision="accepted",
                        pick=dict(end=0),
                        due=int((datetime.fromisoformat(o["due"]) - stamp).total_seconds()),
                    )
                )
        busy = {
            o["driver"] for o in rows.values() if o["state"] in ("assigned", "absent", "returning")
        }
        from .identity import active_drivers

        free = [driver for driver in active_drivers(s, a.depot) if driver not in busy]
        if not free or not jobs:
            raise HTTPException(409, "Need a free driver and packed orders")
        from .routing import depot_config, RoutingError

        factor = options.traffic_factor if options else 1.0
        try:
            config = dict(
                vans=len(free),
                bays=2,
                shift_end=10800,
                load_setup=60,
                load_rate=45,
                **depot_config(factor),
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
                    driver=free[route["van"]],
                    traffic_factor=factor,
                    bay=route["bay"],
                    load_start=(stamp + timedelta(seconds=route["load_start"])).isoformat(),
                    depart=(stamp + timedelta(seconds=route["depart"])).isoformat(),
                    position=i,
                    eta=(stamp + timedelta(seconds=stop["arrival"])).isoformat(),
                )
                record(o, "assigned", a, stamp)
        persist(d, [rows[stop["ref"]] for route in result["routes"] for stop in route["stops"]])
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
        return dict(
            board=view(d, a),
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
            points = [DEPOT, *(STOPS[o["stop"] - 1] for o in rows)]
        return dict(points=road_geometry(points))
    except RoutingError as exc:
        raise HTTPException(503, str(exc)) from exc
