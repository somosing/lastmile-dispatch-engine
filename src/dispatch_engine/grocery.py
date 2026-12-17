"""Per-depot assortment, reservation ledger and grocery checkout."""

import csv
from typing import Literal
from importlib.resources import files
from math import ceil
from uuid import UUID, uuid4
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Body
from fastapi.responses import HTMLResponse
from sqlalchemy import ForeignKey, String, select, CheckConstraint, ForeignKeyConstraint, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from pydantic import Field
from . import depot
from .storage import Base, now
from .delivery import Input
from .order_store import OrderEvent, OrderRow, persist
from .admission import check_capacity

router = APIRouter()
# Illustrative service area. Route estimates use the selected postcode's zone centre.
ZONES = {"48143": 1, "48147": 2, "48155": 3, "48151": 4, "48153": 5}


class Scan(Input):
    version: int = Field(ge=1, strict=True)
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    action: Literal["add", "remove"] = "add"


@router.post("/v1/depot/orders/{ref}/scan")
def scan_unit(ref: str, body: Scan, a=Depends(depot.user)):
    """Count one sellable pack. Checkout already reserved the stock."""
    depot.require(a, "warehouse")
    with depot.Session.begin() as s:
        # Match the lock order of packing and returns. Read only the target order.
        s.get(depot.Depot, a.depot, with_for_update=True)
        row = s.get(OrderRow, (a.depot, ref), with_for_update=True)
        if not row:
            raise HTTPException(404, "Order unavailable")
        if row.version != body.version or row.state != "picking":
            raise HTTPException(409, "Order changed. Refresh and verify counts.")
        required = {i["sku"]: i["qty"] for i in row.details.get("items", [])}
        if body.sku not in required:
            raise HTTPException(409, "SKU does not belong to this order")
        picked = dict(row.details.get("picked", {}))
        delta = 1 if body.action == "add" else -1
        count = picked.get(body.sku, 0) + delta
        if not 0 <= count <= required[body.sku]:
            raise HTTPException(409, "Quantity outside the order limits")
        if count:
            picked[body.sku] = count
        else:
            del picked[body.sku]
        row.details = dict(row.details, picked=picked)
        row.version += 1
        event = dict(
            state=row.state, actor=a.name, at=now().isoformat(), scan=body.sku, delta=delta
        )
        s.add(OrderEvent(depot=a.depot, ref=ref, version=row.version, event=event))
        return dict(version=row.version, picked=picked)


class Product(Base):
    __tablename__ = "products"
    depot_id: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    sku: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(60))
    pack: Mapped[str] = mapped_column(String(60))
    cents: Mapped[int]
    pfand: Mapped[int]
    grams: Mapped[int]
    available: Mapped[int]
    held: Mapped[int] = mapped_column(default=0)
    __table_args__ = (CheckConstraint("available>=0 AND cents>=0 AND pfand>=0 AND grams>0"),)


class Movement(Base):
    __tablename__ = "inventory_moves"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    depot_id: Mapped[str] = mapped_column(String(36))
    sku: Mapped[str] = mapped_column(String(32))
    delta: Mapped[int]
    held_delta: Mapped[int]
    reason: Mapped[str] = mapped_column(String(24))
    ref: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(32))
    at: Mapped[object] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        ForeignKeyConstraint(["depot_id", "sku"], ["products.depot_id", "products.sku"]),
    )


def move(s, p, delta, reason, ref, a, held=0):
    if p.held + held < 0:
        raise HTTPException(409, "Insufficient held quantity")
    p.held += held
    if p.available + delta < 0:
        raise HTTPException(409, f"Insufficient stock for {p.sku}")
    p.available += delta
    s.add(
        Movement(
            id=str(uuid4()),
            depot_id=p.depot_id,
            sku=p.sku,
            delta=delta,
            held_delta=held,
            reason=reason,
            ref=ref,
            actor=a.name,
        )
    )


def restore(s, d, o, a, state):
    for line in o["items"]:
        p = s.get(Product, (d.id, line["sku"]))
        if state == "returned":
            move(s, p, 0, "inspection", o["ref"], a, line["qty"])
        else:
            move(s, p, line["qty"], state, o["ref"], a)


class Article(Input):
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    name: str = Field(min_length=1, max_length=100)
    pack: str = Field(min_length=1, max_length=60)
    category: str = Field(min_length=1, max_length=60)
    cents: int = Field(ge=1, le=100000)
    pfand: int = Field(ge=0, le=10000)
    grams: int = Field(ge=1, le=20000)
    stock: int = Field(ge=0, le=100000)


def load_catalog(s, d, a, articles):
    for item in articles:
        if s.get(Product, (d.id, item.sku)):
            raise HTTPException(409, "SKU already exists")
        p = Product(depot_id=d.id, available=0, **item.model_dump(exclude={"stock"}))
        s.add(p)
        s.flush()
        move(s, p, item.stock, "opening", "catalog", a)


@router.get("/shop", response_class=HTMLResponse)
def shop():
    return files("dispatch_engine").joinpath("shop.html").read_text()


@router.get("/v1/depot/catalog")
def catalog(a=Depends(depot.user)):
    if a.role not in ("customer", "warehouse", "dispatch"):
        raise HTTPException(403, "Catalog unavailable")
    with depot.Session() as s:
        rows = s.scalars(select(Product).where(Product.depot_id == a.depot).order_by(Product.sku))
        return dict(
            postcodes=list(ZONES),
            items=[
                dict(
                    sku=p.sku,
                    name=p.name,
                    category=p.category,
                    pack=p.pack,
                    cents=p.cents,
                    pfand=p.pfand,
                    grams=p.grams,
                    available=p.available,
                    held=p.held if a.role != "customer" else None,
                )
                for p in rows
            ],
        )


@router.post("/v1/depot/catalog")
def add(body: list[Article] = Body(min_length=1, max_length=500), a=Depends(depot.user)):
    from .identity import manager

    manager(a)
    with depot.Session.begin() as s:
        load_catalog(s, s.get(depot.Depot, a.depot, with_for_update=True), a, body)
    return dict(created=len(body))


class Line(Input):
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    qty: int = Field(ge=1, le=50, strict=True)


class Checkout(Input):
    key: UUID
    street: str = Field(min_length=4, max_length=120, pattern=r"\d")
    postcode: str = Field(pattern=r"^\d{5}$")
    items: list[Line] = Field(min_length=1, max_length=50)
    total: int = Field(ge=1, strict=True)


@router.post("/v1/depot/checkout")
def checkout(body: Checkout, a=Depends(depot.user)):
    depot.require(a, "customer")
    if body.postcode not in ZONES:
        raise HTTPException(422, "Outside delivery area")
    quantities = {line.sku: line.qty for line in body.items}
    if len(quantities) != len(body.items):
        raise HTTPException(422, "Combine duplicate products")
    address = f"{body.street.strip()}, {body.postcode} Münster"
    with depot.Session.begin() as s:
        d = s.get(depot.Depot, a.depot, with_for_update=True)
        existing = s.scalar(
            select(OrderRow).where(
                OrderRow.depot == a.depot,
                OrderRow.customer == a.name,
                OrderRow.key == str(body.key),
            )
        )
        if existing:
            x = existing.details
            if (
                x.get("address") != address
                or x.get("total") != body.total
                or {i["sku"]: i["qty"] for i in x["items"]} != quantities
            ):
                raise HTTPException(409, "Order key reused")
            return dict(ref=existing.ref, due=x["due"], total=x["total"])
        items = []
        subtotal = deposit = cases = grams = 0
        groups = {}
        ref = f"MS-{d.next_order}"
        for sku, qty in sorted(quantities.items()):
            p = s.get(Product, (d.id, sku))
            if not p:
                raise HTTPException(409, "Unknown product")
            move(s, p, -qty, "reserved", ref, a)
            items.append(
                dict(sku=sku, qty=qty, name=p.name, pack=p.pack, cents=p.cents, pfand=p.pfand)
            )
            grams += p.grams * qty
            subtotal += p.cents * qty
            deposit += p.pfand * qty
            if p.grams > 10000 or p.pfand >= 150:
                cases += qty
            else:
                group = p.category if p.category in ("Kühlregal", "Haushalt") else "ambient"
                groups[group] = groups.get(group, 0) + qty * p.grams
        if subtotal + deposit != body.total:
            raise HTTPException(409, "Price changed. Refresh basket")
        slots = cases + sum(ceil(g / 10000) for g in groups.values())
        if slots > 20:
            raise HTTPException(409, "Order exceeds van capacity")
        stamp = now()
        from .resources import locate
        from .identity import Organisation

        org = s.get(Organisation, d.id)
        o = dict(
            **locate(s, d, body),
            seller=org.name if org else "Münster demo",
            payment="cash",
            grams=grams,
            ref=ref,
            customer=a.name,
            key=str(body.key),
            address=address,
            stop=ZONES[body.postcode],
            items=items,
            subtotal=subtotal,
            pfand=deposit,
            total=body.total,
            crates=slots,
            version=0,
            events=[],
            due=(stamp + timedelta(hours=2)).isoformat(),
        )
        check_capacity(d, o, stamp)
        depot.record(o, "accepted", a, stamp)
        persist(d, [o])
        return dict(ref=ref, due=o["due"], total=o["total"])


if __name__ == "__main__":
    import argparse
    from .identity import Identity

    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", required=True)
    args = parser.parse_args()
    with depot.Session.begin() as s:
        a = s.scalar(
            select(Identity).where(
                Identity.email == args.admin.lower(), Identity.admin, Identity.active
            )
        )
        if not a:
            parser.error("Unknown administrator")
        with files("dispatch_engine").joinpath("groceries.csv").open(encoding="utf-8") as f:
            load_catalog(
                s,
                s.get(depot.Depot, a.depot, with_for_update=True),
                a,
                [Article(**r) for r in csv.DictReader(f)],
            )
    print("Imported grocery catalogue")


class Adjustment(Input):
    key: UUID
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    qty: int = Field(ge=1, le=10000, strict=True)
    reason: Literal["receipt", "damage", "release", "discard"]


@router.post("/v1/depot/inventory")
def adjust(body: Adjustment, a=Depends(depot.user)):
    depot.require(a, "warehouse")
    with depot.Session.begin() as s:
        s.get(depot.Depot, a.depot, with_for_update=True)
        p = s.get(Product, (a.depot, body.sku))
        if not p:
            raise HTTPException(404, "Unknown SKU")
        previous = s.scalar(
            select(Movement).where(Movement.depot_id == a.depot, Movement.ref == str(body.key))
        )
        delta = {"damage": -body.qty, "receipt": body.qty, "release": body.qty, "discard": 0}[
            body.reason
        ]
        held = -body.qty if body.reason in ("release", "discard") else 0
        if previous:
            if (previous.sku, previous.reason, previous.delta, previous.held_delta) != (
                body.sku,
                body.reason,
                delta,
                held,
            ):
                raise HTTPException(409, "Movement key reused")
        else:
            move(s, p, delta, body.reason, str(body.key), a, held)
        return dict(available=p.available, held=p.held)
