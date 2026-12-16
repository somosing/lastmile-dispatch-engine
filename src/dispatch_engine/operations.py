"""Small, synchronous, single-van waves using the dispatch and delivery models."""

from dataclasses import asdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from importlib.resources import files
from pydantic import Field
from sqlalchemy import ForeignKey, JSON, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .delivery import (
    Delivery,
    ImportRun,
    Input,
    Principal,
    care_only,
    delivery_view,
    import_locked,
    principal,
)
from .schemas import BatchInput
from .solver import adaptive
from .storage import Base, Batch, Session, now

router = APIRouter()
DEPOT = [51.960, 7.63]


class Wave(Base):
    __tablename__ = "waves"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int]
    stock: Mapped[int]
    orders: Mapped[list] = mapped_column(JSON)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("dispatch_batches.id"))


class OrderRequest(Input):
    ref: str = Field(pattern=r"^[A-Z0-9-]{1,24}$")
    crates: int = Field(ge=1, le=12)
    lat: float = Field(ge=51.90, le=52.02)
    lon: float = Field(ge=7.52, le=7.74)


class Change(Input):
    version: int
    action: Literal["accept", "pick", "pack", "load", "cancel", "dispatch"]
    order: OrderRequest | None = None
    ref: str | None = None


@router.get("/operations", response_class=HTMLResponse)
def page():
    return files("dispatch_engine").joinpath("operations.html").read_text()


@router.post("/v1/waves")
def create(p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        w = Wave(id=str(uuid4()), version=1, stock=24, orders=[])
        s.add(w)
        return {"id": w.id}


def get_wave(s, ident, lock=False):
    w = s.get(Wave, str(ident), with_for_update=lock)
    if not w:
        raise HTTPException(404, "Unknown wave")
    return w


@router.get("/v1/waves/{ident}")
def read(ident: UUID, p: Principal = Depends(principal)):
    with Session() as s:
        w = get_wave(s, ident)
        q = select(Delivery).where(Delivery.batch_id == w.batch_id)
        if p.role == "driver":
            q = q.where(Delivery.driver_id == p.actor_id)
        stops = [delivery_view(d) for d in s.scalars(q.order_by(Delivery.stop_number))]
        if p.role == "driver":
            if not stops:
                raise HTTPException(404, "No assigned route")
            return {"stops": stops}
        batch = s.get(Batch, w.batch_id) if w.batch_id else None
        return dict(
            id=w.id,
            version=w.version,
            stock=w.stock,
            orders=w.orders,
            batch_id=w.batch_id,
            stops=stops,
            result=batch.result if batch else None,
        )


def dispatch(s, w, orders, p):
    active = [o for o in orders if o["state"] != "cancelled"]
    if not active or any(o["state"] != "loaded" for o in active):
        raise HTTPException(409, "Load every active order before dispatch")
    epoch = now()
    jobs = []
    for o in active:
        seconds = int((datetime.fromisoformat(o["due"]) - epoch).total_seconds())
        if seconds < 120:
            raise HTTPException(409, "Expired promise for " + o["ref"] + ". Review or cancel.")
        jobs.append(
            dict(
                id=o["ref"],
                lat=o["lat"],
                lon=o["lon"],
                grams=o["crates"] * 15000,
                crates=o["crates"],
                deadline=seconds,
            )
        )
    model = BatchInput(
        depot=DEPOT,
        orders=jobs,
        hard_deadlines=True,
        budget_ms=250,
        vehicles=[dict(id="van-1", grams=300000, crates=20)],
    )
    start = perf_counter()
    result = adaptive(model.problem(), model.budget_ms)
    if result.dropped:
        raise HTTPException(
            409,
            "Cannot send the whole wave. Review capacity or deadlines for "
            + ", ".join(result.dropped),
        )
    payload = model.model_dump()
    data = dict(
        asdict(result),
        wall_ms=(perf_counter() - start) * 1000,
        dropped_count=0,
        strategy=model.strategy,
        routing=model.routing,
        matrix_ms=None,
    )
    bid = str(uuid4())
    s.add(
        Batch(
            id=bid,
            key="wave-" + bid,
            correlation_id=bid,
            status="COMPLETED",
            attempts=1,
            fingerprint=sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest(),
            payload=payload,
            result=data,
        )
    )
    s.flush()
    import_locked(
        s,
        bid,
        ImportRun(
            dispatch_at=epoch,
            driver_by_vehicle={"van-1": "driver-1"},
            items_by_order={o["ref"]: [dict(sku="WATER", quantity=o["crates"])] for o in active},
        ),
        p,
    )
    w.batch_id = bid
    for o in active:
        o["state"] = "dispatched"


@router.post("/v1/waves/{ident}")
def change(ident: UUID, body: Change, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        w = get_wave(s, ident, True)
        if w.version != body.version or w.batch_id:
            raise HTTPException(409, "Wave changed or already dispatched. Refresh.")
        orders = [dict(o) for o in w.orders]
        by_ref = {o["ref"]: o for o in orders}
        if body.action == "accept":
            o = body.order
            if not o or o.ref in by_ref or o.crates > w.stock:
                raise HTTPException(409, "Check reference and available stock")
            stamp = now()
            orders.append(
                dict(
                    o.model_dump(),
                    state="accepted",
                    accepted=stamp.isoformat(),
                    due=(stamp + timedelta(minutes=120)).isoformat(),
                )
            )
            w.stock -= o.crates
        elif body.action == "dispatch":
            dispatch(s, w, orders, p)
        else:
            o = by_ref.get(body.ref)
            stages = {
                "pick": ("accepted", "picked"),
                "pack": ("picked", "packed"),
                "load": ("packed", "loaded"),
            }
            if not o or o["state"] == "cancelled":
                raise HTTPException(409, "Order inactive")
            if body.action == "cancel":
                o["state"] = "cancelled"
                w.stock += o["crates"]
            else:
                required, next_state = stages[body.action]
                if o["state"] != required:
                    raise HTTPException(409, "Complete the previous step first")
                o["state"] = next_state
        w.orders = orders
        w.version += 1
        return {"version": w.version, "batch_id": w.batch_id}
