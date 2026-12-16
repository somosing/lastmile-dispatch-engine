"""Shared warehouse simulation and handoff to the delivery operations workflow."""

from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from importlib.resources import files
from pydantic import Field
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .delivery import Input, Principal, care_only, principal
from .operations import Wave, dispatch
from .storage import Base, Session, now
from .warehouse import admit, direct_seconds, stage

router = APIRouter()


class Warehouse(Base):
    __tablename__ = "warehouses"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int]
    clock: Mapped[int]
    available: Mapped[int]
    config: Mapped[dict] = mapped_column(JSON)
    orders: Mapped[list] = mapped_column(JSON)


class Config(Input):
    stock: int = Field(default=120, ge=1, le=100000)
    pickers: int = Field(default=2, ge=1, le=20)
    bays: int = Field(default=1, ge=1, le=20)
    pick_setup: int = Field(default=60, ge=1, le=3600)
    pick_rate: int = Field(default=90, ge=1, le=3600)
    load_setup: int = Field(default=60, ge=1, le=3600)
    load_rate: int = Field(default=45, ge=1, le=3600)


class Incoming(Input):
    ref: str = Field(pattern=r"^[A-Z0-9-]{1,24}$")
    crates: int = Field(ge=1, le=1000)
    lat: float = Field(ge=51.90, le=52.02)
    lon: float = Field(ge=7.52, le=7.74)
    age_seconds: int = Field(default=0, ge=0, le=86400)


class Intake(Input):
    version: int = Field(ge=1)
    policy: Literal["fifo", "deadline"] = "deadline"
    orders: Annotated[list[Incoming], Field(min_length=1, max_length=100)]


class Update(Input):
    version: int = Field(ge=1)


class Advance(Update):
    seconds: int = Field(ge=1, le=86400)


class Handoff(Update):
    refs: Annotated[list[str], Field(min_length=1, max_length=20)]


def lookup(s, ident, version=None):
    row = s.get(Warehouse, str(ident), with_for_update=version is not None)
    if not row:
        raise HTTPException(404, "Warehouse not found")
    if version is not None and row.version != version:
        raise HTTPException(409, "Warehouse changed. Refresh and retry.")
    return row


def view(row):
    orders = []
    for order in row.orders:
        status = stage(order, row.clock)
        at_risk = (
            order["decision"] == "accepted"
            and not order.get("wave_id")
            and max(row.clock, order["load"]["end"]) + direct_seconds(order["lat"], order["lon"])
            > order["due"]
        )
        orders.append(
            dict(
                order, stage=status, at_risk=at_risk, can_handoff=status == "loaded" and not at_risk
            )
        )
    return dict(
        id=row.id,
        version=row.version,
        clock=row.clock,
        available=row.available,
        config=row.config,
        orders=orders,
    )


@router.get("/warehouse", response_class=HTMLResponse)
def page():
    return files("dispatch_engine").joinpath("warehouse.html").read_text()


@router.post("/v1/warehouses")
def create(body: Config, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        row = Warehouse(
            id=str(uuid4()),
            version=1,
            clock=0,
            available=body.stock,
            config=body.model_dump(),
            orders=[],
        )
        s.add(row)
        return view(row)


@router.get("/v1/warehouses/{ident}")
def read(ident: UUID, p: Principal = Depends(principal)):
    care_only(p)
    with Session() as s:
        return view(lookup(s, ident))


@router.post("/v1/warehouses/{ident}/intake")
def intake(ident: UUID, body: Intake, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        row = lookup(s, ident, body.version)
        incoming = [o.model_dump() for o in body.orders]
        refs = [o["ref"] for o in incoming]
        if len(set(refs)) != len(refs) or set(refs) & {o["ref"] for o in row.orders}:
            raise HTTPException(409, "Order references must be unique within the warehouse")
        row.orders, row.available = admit(
            row.orders, row.available, row.clock, row.config, incoming, body.policy
        )
        row.version += 1
        return view(row)


@router.post("/v1/warehouses/{ident}/advance")
def advance(ident: UUID, body: Advance, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        row = lookup(s, ident, body.version)
        row.clock += body.seconds
        row.version += 1
        return view(row)


@router.post("/v1/warehouses/{ident}/cancel/{ref}")
def cancel(ident: UUID, ref: str, body: Update, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        row = lookup(s, ident, body.version)
        orders = [dict(o) for o in row.orders]
        order = next((o for o in orders if o["ref"] == ref), None)
        if not order or stage(order, row.clock) != "queued":
            raise HTTPException(409, "Only orders whose picking has not started can be cancelled")
        row.available += order["crates"]
        order["decision"] = "cancelled"
        row.orders = orders
        row.version += 1
        return view(row)


@router.post("/v1/warehouses/{ident}/handoff")
def handoff(ident: UUID, body: Handoff, p: Principal = Depends(principal)):
    care_only(p)
    with Session.begin() as s:
        row = lookup(s, ident, body.version)
        orders = [dict(o) for o in row.orders]
        by_ref = {o["ref"]: o for o in orders}
        if len(set(body.refs)) != len(body.refs) or any(
            ref not in by_ref or stage(by_ref[ref], row.clock) != "loaded" for ref in body.refs
        ):
            raise HTTPException(409, "Select distinct loaded orders")
        if sum(by_ref[ref]["crates"] for ref in body.refs) > 20:
            raise HTTPException(409, "Selected orders exceed van capacity")
        stamp = now()
        wave_orders = []
        for ref in body.refs:
            o = by_ref[ref]
            due = stamp + timedelta(seconds=o["due"] - row.clock)
            wave_orders.append(
                dict(
                    ref=ref,
                    crates=o["crates"],
                    lat=o["lat"],
                    lon=o["lon"],
                    state="loaded",
                    accepted=(due - timedelta(hours=2)).isoformat(),
                    due=due.isoformat(),
                )
            )
        wave = Wave(id=str(uuid4()), version=1, stock=0, orders=[])
        s.add(wave)
        dispatch(s, wave, wave_orders, p)
        wave.orders = [dict(o) for o in wave_orders]
        for ref in body.refs:
            by_ref[ref]["wave_id"] = wave.id
        row.orders = orders
        row.version += 1
        return dict(warehouse=view(row), wave_id=wave.id)
