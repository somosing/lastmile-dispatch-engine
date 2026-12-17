"""Fleet scheduling simulation with transactional publication and driver handoff."""

from dataclasses import asdict, replace
from datetime import timedelta
from hashlib import sha256
from importlib.resources import files
import json
from time import perf_counter
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import Field
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .delivery import ImportRun, Input, Principal, care_only, import_locked, principal
from .domain import Route, Stop, evaluate
from .fleet import plan, receive, recover
from .operations import Wave
from .schemas import BatchInput
from .storage import Base, Batch, Session, now
from .warehouse import DEPOT
from .warehouse_api import Config, Incoming

router = APIRouter()


class FleetConfig(Config):
    bays: int = Field(default=2, ge=1, le=20)
    vans: int = Field(default=3, ge=1, le=3)
    shift_end: int = Field(default=14400, ge=600, le=86400)


class FleetBoard(Base):
    __tablename__ = "fleet_boards"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int]
    clock: Mapped[int]
    available: Mapped[int]
    config: Mapped[dict] = mapped_column(JSON)
    orders: Mapped[list] = mapped_column(JSON)
    trips: Mapped[list] = mapped_column(JSON)


class Update(Input):
    version: int = Field(ge=1)


class Intake(Update):
    orders: Annotated[list[Incoming], Field(min_length=1, max_length=30)]


class PlanRequest(Update):
    policy: Literal["adaptive", "insertion", "sequential"] = "adaptive"


class Advance(Update):
    seconds: int = Field(ge=1, le=86400)


def lookup(s, ident, version=None):
    board = s.get(FleetBoard, str(ident), with_for_update=version is not None)
    if not board:
        raise HTTPException(404, "Fleet board not found")
    if version is not None and board.version != version:
        raise HTTPException(409, "Fleet board changed. Refresh and retry.")
    return board


def view(b):
    return dict(
        id=b.id,
        version=b.version,
        clock=b.clock,
        available=b.available,
        config=b.config,
        orders=b.orders,
        trips=b.trips,
    )


def calculate(b, policy):
    return plan(b.orders, b.clock, b.config, b.trips, policy)


@router.get("/fleet", response_class=HTMLResponse)
def page():
    return files("dispatch_engine").joinpath("fleet.html").read_text()


@router.post("/v1/fleets")
def create(body: FleetConfig, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = FleetBoard(
            id=str(uuid4()),
            version=1,
            clock=0,
            available=body.stock,
            config=body.model_dump(),
            orders=[],
            trips=[],
        )
        s.add(b)
        return view(b)


@router.get("/v1/fleets/{ident}")
def read(ident: UUID, p: Principal = Depends(principal)):
    care_only(p)
    with Session() as s:
        return view(lookup(s, ident))


@router.post("/v1/fleets/{ident}/intake")
def intake(ident: UUID, body: Intake, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = lookup(s, ident, body.version)
        incoming = [o.model_dump() for o in body.orders]
        refs = [o["ref"] for o in incoming]
        if len(set(refs)) != len(refs) or set(refs) & {o["ref"] for o in b.orders}:
            raise HTTPException(409, "Order references must be unique")
        pending = sum(o["decision"] == "accepted" and not o.get("trip_id") for o in b.orders)
        if pending + len(incoming) > 30:
            raise HTTPException(409, "Plan the pending orders before receiving more than 30")
        b.orders, b.available = receive(b.orders, b.available, b.clock, b.config, incoming)
        b.version += 1
        return view(b)


@router.post("/v1/fleets/{ident}/preview")
def preview(ident: UUID, body: PlanRequest, p: Principal = Depends(principal)):
    care_only(p)
    with Session() as s:
        b = lookup(s, ident)
        if b.version != body.version:
            raise HTTPException(409, "Fleet board changed. Refresh and retry.")
        return calculate(b, body.policy)


@router.post("/v1/fleets/{ident}/publish")
def publish(ident: UUID, body: PlanRequest, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = lookup(s, ident, body.version)
        started = perf_counter()
        result = calculate(b, body.policy)
        planning_ms = round((perf_counter() - started) * 1000, 3)
        if not result["routes"]:
            raise HTTPException(409, "No feasible routes to publish")
        orders = [dict(o) for o in b.orders]
        by_ref = {o["ref"]: o for o in orders}
        trips = list(b.trips)
        for route in result["routes"]:
            tid = str(uuid4())
            trips.append(
                dict(
                    route,
                    id=tid,
                    status="planned",
                    wave_id=None,
                    speed_kmh=b.config.get("speed_kmh", 25),
                    planning_ms=planning_ms,
                    policy=result.get("selected_policy", result["policy"]),
                )
            )
            for stop in route["stops"]:
                by_ref[stop["ref"]]["trip_id"] = tid
        b.orders, b.trips = orders, trips
        b.version += 1
        return view(b)


@router.post("/v1/fleets/{ident}/advance")
def advance(ident: UUID, body: Advance, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = lookup(s, ident, body.version)
        departures = [t["depart"] for t in b.trips if t["status"] == "planned"]
        if departures and min(departures) <= b.clock:
            raise HTTPException(409, "Release the due departure before advancing")
        b.clock = (
            min(b.clock + body.seconds, min(departures)) if departures else b.clock + body.seconds
        )
        b.version += 1
        return view(b)


def release_trip(s, trip, orders, clock, config, principal):
    """Create the existing driver workflow from the published sequence."""
    stamp = now()
    van = f"van-{trip['van'] + 1}"
    driver = f"driver-{trip['van'] + 1}"
    jobs = []
    for stop in trip["stops"]:
        o = orders[stop["ref"]]
        jobs.append(
            dict(
                id=o["ref"],
                lat=o["lat"],
                lon=o["lon"],
                grams=o["crates"] * 15000,
                crates=o["crates"],
                deadline=o["due"] - clock,
            )
        )
    model = BatchInput(
        depot=list(DEPOT),
        speed_kmh=trip.get("speed_kmh", 25),
        orders=jobs,
        hard_deadlines=True,
        vehicles=[dict(id=van, grams=300000, crates=20, shift_end=config["shift_end"] - clock)],
    )
    problem = model.problem()
    route = Route(van, tuple(Stop(stop["ref"], stop["arrival"] - clock) for stop in trip["stops"]))
    result = replace(evaluate(problem, (route,), ()), solver_used="fleet-" + trip["policy"])
    payload = model.model_dump()
    bid = str(uuid4())
    s.add(
        Batch(
            id=bid,
            key="fleet-" + bid,
            correlation_id=bid,
            status="COMPLETED",
            attempts=1,
            fingerprint=sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            payload=payload,
            result=dict(
                asdict(result),
                wall_ms=trip["planning_ms"],
                dropped_count=0,
                strategy="fleet-" + trip["policy"],
                routing="approximate",
            ),
        )
    )
    s.flush()
    import_locked(
        s,
        bid,
        ImportRun(
            dispatch_at=stamp,
            driver_by_vehicle={van: driver},
            items_by_order={o["id"]: [dict(sku="WATER", quantity=o["crates"])] for o in jobs},
        ),
        principal,
    )
    wave_orders = [
        dict(
            ref=o["id"],
            crates=o["crates"],
            lat=o["lat"],
            lon=o["lon"],
            state="dispatched",
            accepted=(stamp + timedelta(seconds=o["deadline"] - 7200)).isoformat(),
            due=(stamp + timedelta(seconds=o["deadline"])).isoformat(),
        )
        for o in jobs
    ]
    wave = Wave(id=str(uuid4()), version=1, stock=0, orders=wave_orders, batch_id=bid)
    s.add(wave)
    s.flush()
    return wave.id


@router.post("/v1/fleets/{ident}/release")
def release(ident: UUID, body: Update, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = lookup(s, ident, body.version)
        trips = [dict(t) for t in b.trips]
        due = [t for t in trips if t["status"] == "planned" and t["depart"] == b.clock]
        if not due:
            raise HTTPException(409, "Advance to the next departure first")
        orders = {o["ref"]: o for o in b.orders}
        for trip in due:
            trip["wave_id"] = release_trip(s, trip, orders, b.clock, b.config, p)
            trip["status"] = "released"
        b.trips = trips
        b.version += 1
        return view(b)


class Incident(Update):
    kind: Literal["breakdown", "traffic"]
    van: int = Field(default=1, ge=1, le=3)
    minutes: int = Field(default=60, ge=1, le=240)
    speed_kmh: int = Field(default=15, ge=5, le=25)
    apply: bool = False


@router.post("/v1/fleets/{ident}/incident")
def incident(ident: UUID, body: Incident, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        b = lookup(s, ident, body.version)
        start = perf_counter()
        try:
            report, config, fixed = recover(
                b.orders,
                b.trips,
                b.clock,
                b.config,
                body.kind,
                body.van - 1,
                body.minutes,
                body.speed_kmh,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not body.apply:
            return report
        elapsed = round((perf_counter() - start) * 1000, 3)
        fixed_ids = {t["id"] for t in fixed}
        orders = [dict(o) for o in b.orders]
        by_ref = {o["ref"]: o for o in orders}
        for o in orders:
            if o.get("trip_id") and o["trip_id"] not in fixed_ids:
                o["trip_id"] = None
        trips = list(fixed)
        for route in report["routes"]:
            tid = str(uuid4())
            trips.append(
                dict(
                    route,
                    id=tid,
                    status="planned",
                    wave_id=None,
                    policy="recovery",
                    planning_ms=elapsed,
                    speed_kmh=config.get("speed_kmh", 25),
                )
            )
            for stop in route["stops"]:
                by_ref[stop["ref"]]["trip_id"] = tid
        b.config, b.orders, b.trips = config, orders, trips
        b.version += 1
        return view(b)
