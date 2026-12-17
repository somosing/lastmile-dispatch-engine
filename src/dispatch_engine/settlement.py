"""Cash on delivery, full-pack empties and independent return reconciliation."""

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import JSON, ForeignKeyConstraint, String, select
from sqlalchemy.orm import Mapped, mapped_column
from .delivery import Input
from .storage import Base, now


class Handover(Base):
    __tablename__ = "handovers"
    depot: Mapped[str] = mapped_column(String(36), primary_key=True)
    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    record: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["depot", "ref"], ["depot_orders.depot", "depot_orders.ref"]),
    )


class Count(Input):
    sku: str = Field(pattern=r"^[A-Z0-9_-]{1,32}$")
    qty: int = Field(strict=True, ge=1, le=50)


class Cash(Input):
    cents: int = Field(strict=True, ge=0, le=100000000)
    empties: list[Count] = Field(default_factory=list, max_length=50)


def counts(body):
    units = {x.sku: x.qty for x in body.empties}
    if len(units) != len(body.empties):
        raise HTTPException(422, "Combine duplicate empty packs")
    return units


def settle(d, o, body, stamp):
    if not body:
        raise HTTPException(422, "Record the cash and empties in the driver app")
    units = counts(body)
    lines = []
    for sku, qty in units.items():
        p = next((x for x in o["items"] if x["sku"] == sku), None)
        if not p or not p["pfand"]:
            raise HTTPException(422, "Unknown returnable pack")
        lines.append(dict(sku=sku, qty=qty, pfand=p["pfand"], pack=p["pack"], name=p["name"]))
    # Bound reverse logistics to outbound units of the same pack for this release.
    limit = {i["sku"]: i["qty"] for i in o["items"]}
    if any(n > limit.get(k, 0) for k, n in units.items()):
        raise HTTPException(409, "Empty packs exceed this delivery")
    credit = sum(x["qty"] * x["pfand"] for x in lines)
    if body.cents != o["total"] - credit or body.cents < 0:
        raise HTTPException(409, "Cash must match order less return credit")
    o["receipt"] = dict(
        number=f"{d.id}-{o['ref']}",
        at=stamp.isoformat(),
        credit=credit,
        cents=body.cents,
        empties=lines,
    )


def records(s, depot_id, refs=None):
    query = select(Handover).where(Handover.depot == depot_id)
    if refs is None:
        return {r.ref: r.record for r in s.scalars(query)}
    # Large live queues can exceed a database driver's bind-parameter limit.
    refs = list(refs)
    result = {}
    for start in range(0, len(refs), 500):
        rows = s.scalars(query.where(Handover.ref.in_(refs[start : start + 500])))
        result.update((r.ref, r.record) for r in rows)
    return result


def outstanding(s, depot_id):
    """Keep drivers and vehicles occupied until the warehouse accepts their cash."""
    from .order_store import OrderRow

    return s.execute(
        select(OrderRow.driver, OrderRow.details["vehicle"].as_string()).where(
            OrderRow.depot == depot_id, OrderRow.handover_pending.is_(True)
        )
    ).all()


def invoice(o, billing):
    """Group gross cents by operator-supplied rate. Round once per rate, half up."""
    if not billing:
        return None
    by_rate = {}
    for i in o["items"]:
        rate = billing["rates"][i["sku"]]
        by_rate[rate] = by_rate.get(rate, 0) + i["qty"] * i["cents"]
    deposit = o["pfand"] - o["receipt"]["credit"]
    if deposit:
        rate = billing["deposit_rate"]
        by_rate[rate] = by_rate.get(rate, 0) + deposit
    lines = []
    for rate, gross in sorted(by_rate.items()):
        tax = (2 * gross * rate + 10000 + rate) // (2 * (10000 + rate))
        lines.append(dict(rate=rate, net=gross - tax, tax=tax, gross=gross))
    return dict(issuer=billing["issuer"], tax_id=billing["tax_id"], lines=lines)
