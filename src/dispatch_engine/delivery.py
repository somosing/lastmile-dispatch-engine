"""Local delivery operations API layered on completed dispatch batches."""

import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from importlib.resources import files
from typing import Annotated, Literal
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from .storage import Base, Batch, Session, now
from .recovery import RecoveryStop, TravelUnavailable, recovery_options, road_travel

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
Identifier = Annotated[str, Field(min_length=1, max_length=128)]
Status = Literal[
    "ASSIGNED", "ARRIVED", "FAILED_ATTEMPT", "RETRY_SCHEDULED", "DELIVERED", "CANCELLED"
]
Action = Literal["arrived", "attempt_failed", "retry_scheduled", "delivered", "cancelled"]
Reason = Literal[
    "CUSTOMER_UNAVAILABLE", "ADDRESS_ISSUE", "VEHICLE_ISSUE", "CUSTOMER_REQUEST", "OTHER"
]


class DeliveryRun(Base):
    __tablename__ = "delivery_runs"
    batch_id: Mapped[str] = mapped_column(ForeignKey("dispatch_batches.id"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    dispatch_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, nullable=False
    )


class Delivery(Base):
    __tablename__ = "deliveries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("delivery_runs.batch_id"), nullable=False)
    order_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    driver_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    vehicle_id: Mapped[str] = mapped_column(String(128), nullable=False)
    stop_number: Mapped[int] = mapped_column(Integer, nullable=False)
    address: Mapped[str | None] = mapped_column(String(240))
    items: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    grams: Mapped[int] = mapped_column(Integer, nullable=False)
    crates: Mapped[int] = mapped_column(Integer, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    promised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, nullable=False
    )
    __table_args__ = (UniqueConstraint("batch_id", "order_ref"),)


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"
    delivery_id: Mapped[str] = mapped_column(ForeignKey("deliveries.id"), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    actor: Mapped[str] = mapped_column(String(160), nullable=False)
    request_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now, nullable=False
    )
    __table_args__ = (UniqueConstraint("delivery_id", "version"),)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrderLine(Input):
    sku: Identifier
    quantity: Annotated[int, Field(ge=1, le=10000)]


class ImportRun(Input):
    dispatch_at: AwareDatetime
    driver_by_vehicle: dict[Identifier, Identifier]
    address_by_order: dict[Identifier, Annotated[str, Field(min_length=1, max_length=240)]] = Field(
        default_factory=dict
    )
    items_by_order: dict[Identifier, Annotated[list[OrderLine], Field(max_length=100)]] = Field(
        default_factory=dict
    )


class EventInput(Input):
    event_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    action: Action
    reason: Reason | None = None
    retry_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if (self.action in ("attempt_failed", "cancelled")) != (self.reason is not None):
            raise ValueError("reason is required only for failed attempts and cancellation")
        if (self.action == "retry_scheduled") != (self.retry_at is not None):
            raise ValueError("retry_at is required only for retry_scheduled")
        return self


class RecoveryInput(Input):
    lat: Annotated[float, Field(ge=-90, le=90)]
    lon: Annotated[float, Field(ge=-180, le=180)]
    retry_not_before: AwareDatetime


@dataclass(frozen=True)
class Principal:
    role: Literal["care", "driver"]
    actor_id: str


def principal(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
    raw = os.getenv("DELIVERY_TOKENS_JSON", "")
    try:
        tokens = json.loads(raw)
        if not isinstance(tokens, dict) or not tokens:
            raise ValueError
        for token, entry in tokens.items():
            if (
                not isinstance(token, str)
                or not token
                or not isinstance(entry, dict)
                or entry.get("role") not in ("care", "driver")
                or not isinstance(entry.get("actor_id"), str)
                or not 1 <= len(entry["actor_id"]) <= 128
            ):
                raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(503, "Delivery access is not configured") from None
    if credentials:
        supplied = credentials.credentials.encode("utf-8")
        for token, entry in tokens.items():
            if secrets.compare_digest(token.encode("utf-8"), supplied):
                return Principal(entry["role"], entry["actor_id"])
    raise HTTPException(401, "Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})


def care_only(p: Principal):
    if p.role != "care":
        raise HTTPException(403, "Care access required")


def allowed_delivery(s, delivery_id: str, p: Principal, lock=False):
    query = select(Delivery).where(Delivery.id == delivery_id)
    if lock:
        query = query.with_for_update()
    d = s.scalar(query)
    if d is None or (p.role == "driver" and d.driver_id != p.actor_id):
        raise HTTPException(404, "Delivery not found")
    return d


def delivery_view(d):
    return {
        key: getattr(d, key)
        for key in (
            "id",
            "batch_id",
            "order_ref",
            "driver_id",
            "vehicle_id",
            "stop_number",
            "address",
            "items",
            "grams",
            "crates",
            "lat",
            "lon",
            "promised_at",
            "planned_arrival_at",
            "retry_at",
            "status",
            "version",
            "created_at",
            "updated_at",
        )
    }


def event_view(e):
    return {
        "event_id": e.event_id,
        "version": e.version,
        "action": e.action,
        "actor": e.actor,
        "data": e.request_data,
        "created_at": e.created_at,
    }


@router.post("/v1/delivery-runs/{batch_id}/import")
def import_run(batch_id: str, body: ImportRun, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        return import_locked(s, batch_id, body, p)


def import_locked(s, batch_id, body, p):
    canonical = body.model_dump(mode="json")
    canonical["dispatch_at"] = body.dispatch_at.astimezone(timezone.utc).isoformat()
    fingerprint = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    batch = s.scalar(select(Batch).where(Batch.id == batch_id).with_for_update())
    if not batch:
        raise HTTPException(404, "Batch not found")
    if batch.status != "COMPLETED" or not batch.result:
        raise HTTPException(409, "Batch must be completed")
    existing = s.get(DeliveryRun, batch_id)
    if existing:
        if existing.fingerprint != fingerprint:
            raise HTTPException(409, "Batch already imported with different settings")
    else:
        routes = batch.result["routes"]
        orders = {o["id"]: o for o in batch.payload["orders"]}
        if (set(body.address_by_order) | set(body.items_by_order)) - set(orders):
            raise HTTPException(422, "Order details contain an unknown order reference")
        if any(r["vehicle_id"] not in body.driver_by_vehicle for r in routes if r["stops"]):
            raise HTTPException(422, "A driver is required for every used vehicle")
        if len(set(body.driver_by_vehicle.values())) != len(body.driver_by_vehicle):
            raise HTTPException(422, "A driver cannot be assigned to multiple vehicles")
        start = body.dispatch_at.astimezone(timezone.utc)
        s.add(DeliveryRun(batch_id=batch_id, fingerprint=fingerprint, dispatch_at=start))
        s.flush()
        for route in routes:
            for number, stop in enumerate(route["stops"], 1):
                ref = stop["order_id"]
                order = orders[ref]
                ident = str(uuid5(NAMESPACE_URL, json.dumps([batch_id, ref])))
                d = Delivery(
                    id=ident,
                    batch_id=batch_id,
                    order_ref=ref,
                    driver_id=body.driver_by_vehicle[route["vehicle_id"]],
                    vehicle_id=route["vehicle_id"],
                    stop_number=number,
                    address=body.address_by_order.get(ref),
                    items=canonical["items_by_order"].get(ref, []),
                    grams=order["grams"],
                    crates=order["crates"],
                    lat=order["lat"],
                    lon=order["lon"],
                    promised_at=start + timedelta(seconds=order["deadline"]),
                    planned_arrival_at=start + timedelta(seconds=stop["arrival"]),
                    status="ASSIGNED",
                    version=1,
                )
                s.add(d)
                s.flush()
                s.add(
                    DeliveryEvent(
                        delivery_id=ident,
                        event_id=str(uuid5(NAMESPACE_URL, "assigned:" + ident)),
                        version=1,
                        action="assigned",
                        actor="care:" + p.actor_id,
                        request_data={"batch_id": batch_id},
                    )
                )
    deliveries = s.scalars(
        select(Delivery)
        .where(Delivery.batch_id == batch_id)
        .order_by(Delivery.vehicle_id, Delivery.stop_number)
    ).all()
    return {
        "batch_id": batch_id,
        "deliveries": [delivery_view(d) for d in deliveries],
        "unplanned_order_ids": batch.result.get("dropped", []),
    }


@router.get("/v1/deliveries")
def search_deliveries(
    order_ref: str | None = None,
    driver_id: str | None = None,
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    p: Principal = Depends(principal),
):
    if p.role == "driver":
        if driver_id and driver_id != p.actor_id:
            raise HTTPException(403, "Cannot search another driver")
        driver_id = p.actor_id
    query = select(Delivery)
    if order_ref:
        query = query.where(Delivery.order_ref == order_ref)
    if driver_id:
        query = query.where(Delivery.driver_id == driver_id)
    if status:
        query = query.where(Delivery.status == status)
    with Session() as s:
        rows = s.scalars(query.order_by(Delivery.created_at.desc(), Delivery.id).limit(limit)).all()
        return {"deliveries": [delivery_view(d) for d in rows]}


@router.get("/v1/deliveries/{delivery_id}")
def delivery_detail(delivery_id: UUID, p: Principal = Depends(principal)):
    with Session() as s:
        d = allowed_delivery(s, str(delivery_id), p)
        events = s.scalars(
            select(DeliveryEvent)
            .where(DeliveryEvent.delivery_id == d.id)
            .order_by(DeliveryEvent.version)
        ).all()
        return {"delivery": delivery_view(d), "events": [event_view(e) for e in events]}


@router.post("/v1/deliveries/{delivery_id}/recovery-options")
def propose_recovery(delivery_id: UUID, body: RecoveryInput, p: Principal = Depends(principal)):
    care_only(p)
    with Session() as s:
        target = allowed_delivery(s, str(delivery_id), p)
        return proposal(s, target, body)


def proposal(s, target, body):
    if target.status != "FAILED_ATTEMPT":
        raise HTTPException(409, "Only failed attempts can be reviewed")
    run = s.get(DeliveryRun, target.batch_id)
    batch = s.get(Batch, target.batch_id)
    others = s.scalars(
        select(Delivery)
        .where(
            Delivery.batch_id == target.batch_id,
            Delivery.vehicle_id == target.vehicle_id,
            Delivery.id != target.id,
            Delivery.status.notin_(("DELIVERED", "CANCELLED")),
        )
        .order_by(Delivery.stop_number)
    ).all()
    if any(d.status in ("ARRIVED", "FAILED_ATTEMPT") for d in others):
        raise HTTPException(409, "Resolve other active attempts before planning a recovery")
    if len(others) > 97:
        raise HTTPException(422, "Recovery planning supports at most 97 other stops")
    orders = {o["id"]: o for o in batch.payload["orders"]}
    vehicle = next(v for v in batch.payload["vehicles"] if v["id"] == target.vehicle_id)
    start = run.dispatch_at
    earliest = body.retry_not_before.astimezone(timezone.utc)

    def stop(d, not_before=None):
        order = orders[d.order_ref]
        ready = start + timedelta(seconds=order["earliest"])
        if d.retry_at:
            ready = max(ready, d.retry_at)
        if not_before:
            ready = max(ready, not_before)
        return RecoveryStop(d.order_ref, d.lat, d.lon, ready, d.promised_at, order["service"])

    remaining = [stop(d) for d in others]
    failed = stop(target, earliest)
    depot = tuple(batch.payload["depot"])
    position = (body.lat, body.lon)
    mode = batch.payload.get("routing", "approximate")
    travel = None
    if mode == "osrm":
        points = [position, depot, (failed.lat, failed.lon)] + [(d.lat, d.lon) for d in remaining]
        try:
            travel = road_travel(points)
        except TravelUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
    as_of = now()
    result = recovery_options(
        remaining,
        failed,
        position,
        depot,
        as_of,
        start + timedelta(seconds=vehicle["shift_end"]),
        batch.payload.get("speed_kmh", 25),
        batch.payload.get("road_factor", 1.35),
        travel,
    )
    return {
        "as_of": as_of,
        "travel_model": mode,
        "target": target.order_ref,
        "version_snapshot": {d.id: d.version for d in [target, *others]},
        "proposal_only": True,
        **result,
    }


class Approval(RecoveryInput):
    version_snapshot: dict[str, int]
    sequence: list[str]


@router.post("/v1/deliveries/{delivery_id}/publish")
def publish(delivery_id: UUID, body: Approval, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        target = allowed_delivery(s, str(delivery_id), p)
        # Lock in a consistent order, refreshing any stale identity-map entries.
        rows = s.scalars(
            select(Delivery)
            .where(Delivery.batch_id == target.batch_id, Delivery.vehicle_id == target.vehicle_id)
            .order_by(Delivery.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        plan = proposal(s, target, body)
        best = plan["recommended"]
        if (
            not best
            or plan["version_snapshot"] != body.version_snapshot
            or [leg["order_ref"] for leg in best["schedule"]] != body.sequence
        ):
            raise HTTPException(409, "Route changed or no longer feasible. Recalculate.")
        active = {d.order_ref: d for d in rows if d.id in body.version_snapshot}
        offset = max((d.stop_number for d in rows if d.id not in body.version_snapshot), default=0)
        for i, leg in enumerate(best["schedule"], offset + 1):
            d = active[leg["order_ref"]]
            d.stop_number = i
            d.planned_arrival_at = leg["arrival_at"]
            d.version += 1
            d.updated_at = now()
            if d.id == target.id:
                d.status = "RETRY_SCHEDULED"
                d.retry_at = body.retry_not_before
            s.add(
                DeliveryEvent(
                    delivery_id=d.id,
                    event_id=str(uuid5(NAMESPACE_URL, f"route:{d.id}:{d.version}")),
                    version=d.version,
                    action="route_published",
                    actor="care:" + p.actor_id,
                    request_data={
                        "stop": i,
                        "eta": d.planned_arrival_at.isoformat(),
                        "retry": target.order_ref,
                        "retry_not_before": body.retry_not_before.isoformat(),
                    },
                )
            )
        return {"published": best}


TRANSITIONS = {
    "arrived": ({"ASSIGNED", "RETRY_SCHEDULED"}, "ARRIVED", "driver"),
    "attempt_failed": ({"ASSIGNED", "ARRIVED", "RETRY_SCHEDULED"}, "FAILED_ATTEMPT", "driver"),
    "delivered": ({"ASSIGNED", "ARRIVED", "RETRY_SCHEDULED"}, "DELIVERED", "driver"),
    "retry_scheduled": ({"FAILED_ATTEMPT"}, "RETRY_SCHEDULED", "care"),
    "cancelled": (
        {"ASSIGNED", "ARRIVED", "FAILED_ATTEMPT", "RETRY_SCHEDULED"},
        "CANCELLED",
        "care",
    ),
}


@router.post("/v1/deliveries/{delivery_id}/events")
def record_event(delivery_id: UUID, body: EventInput, p: Principal = Depends(principal)):
    with Session.begin() as s:
        d = allowed_delivery(s, str(delivery_id), p, lock=True)
        allowed, next_status, role = TRANSITIONS[body.action]
        if p.role != role:
            raise HTTPException(403, role + " access required")
        data = body.model_dump(mode="json")
        actor = p.role + ":" + p.actor_id
        existing = s.get(DeliveryEvent, (d.id, str(body.event_id)))
        if existing:
            if existing.actor != actor or existing.request_data != data:
                raise HTTPException(409, "Event ID already used with different data")
            return {
                "delivery": delivery_view(d),
                "event_version": existing.version,
                "duplicate": True,
            }
        if d.version != body.expected_version:
            raise HTTPException(409, "Version changed; reload the delivery")
        if d.status not in allowed:
            raise HTTPException(409, "Transition is not valid from " + d.status)
        if body.action == "retry_scheduled" and body.retry_at <= now():
            raise HTTPException(422, "Retry time must be in the future")
        if (
            p.role == "driver"
            and d.status == "RETRY_SCHEDULED"
            and d.retry_at
            and d.retry_at > now()
        ):
            raise HTTPException(409, "Retry time has not arrived")
        d.status = next_status
        d.version += 1
        d.updated_at = now()
        if body.action == "retry_scheduled":
            d.retry_at = body.retry_at.astimezone(timezone.utc)
        s.add(
            DeliveryEvent(
                delivery_id=d.id,
                event_id=str(body.event_id),
                version=d.version,
                action=body.action,
                actor=actor,
                request_data=data,
            )
        )
        return {"delivery": delivery_view(d), "event_version": d.version, "duplicate": False}


@router.get("/care", response_class=HTMLResponse, include_in_schema=False)
def care_page():
    return files("dispatch_engine").joinpath("care.html").read_text(encoding="utf-8")
