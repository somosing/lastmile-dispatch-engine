"""Scoped order reads for operational views and cursor-based history."""

from sqlalchemy import ForeignKey, Integer, or_, select
from sqlalchemy.orm import Mapped, mapped_column
from .storage import Base
from .order_store import OrderRow, read_orders

TERMINAL = ("delivered", "cancelled", "returned")
HISTORY_SIZE = 50


def scoped(depot_id, actor=None):
    query = select(OrderRow).where(OrderRow.depot == depot_id)
    if actor and actor.role == "customer":
        query = query.where(OrderRow.customer == actor.name)
    if actor and actor.role == "driver":
        query = query.where(OrderRow.driver == actor.name)
    return query


def history_numbers(s, depot_id, actor, before=None, limit=HISTORY_SIZE):
    query = scoped(depot_id, actor).where(OrderRow.state.in_(TERMINAL))
    if before is not None:
        query = query.where(OrderRow.number < before)
    return list(
        s.scalars(
            query.with_only_columns(OrderRow.number).order_by(OrderRow.number.desc()).limit(limit)
        )
    )


def board_orders(d, actor):
    from sqlalchemy.orm import object_session

    s = object_session(d)
    numbers = history_numbers(s, d.id, actor, limit=HISTORY_SIZE + 1)
    recent = numbers[:HISTORY_SIZE]
    pending = OrderRow.handover_pending.is_(True)
    visible = or_(OrderRow.state.not_in(TERMINAL), OrderRow.number.in_(recent))
    if actor.role in ("dispatch", "warehouse"):
        visible = or_(visible, pending, OrderRow.handover_disputed.is_(True))
    rows = read_orders(d, actor, criterion=visible)
    cursor = recent[-1] if len(numbers) > HISTORY_SIZE else None
    return rows, cursor


class DeliveryTotals(Base):
    __tablename__ = "depot_delivery_totals"
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    delivered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    on_time: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


def delivery_stats(s, depot_id):
    """Constant-size read of lifetime counts maintained with order writes."""
    totals = s.get(DeliveryTotals, depot_id)
    return dict(
        delivered=totals.delivered if totals else 0, on_time=totals.on_time if totals else 0
    )


def count_delivery(s, depot_id, order):
    from datetime import datetime

    totals = s.get(DeliveryTotals, depot_id)
    if not totals:
        totals = DeliveryTotals(depot=depot_id, delivered=0, on_time=0)
        s.add(totals)
    totals.delivered += 1
    if datetime.fromisoformat(order["events"][-1]["at"]) <= datetime.fromisoformat(order["due"]):
        totals.on_time += 1


def driver_work(d, driver, latest=False):
    """Load open stops plus the most recent reported stop for retry positioning."""
    from sqlalchemy.orm import object_session
    from .order_store import OrderEvent

    rows = read_orders(d, driver=driver, states=("assigned", "absent", "returning"))
    if latest:
        ref = object_session(d).scalar(
            select(OrderRow.ref)
            .join(OrderEvent)
            .where(
                OrderRow.depot == d.id,
                OrderRow.driver == driver,
                OrderRow.state.in_(("absent", "delivered", "returning", "returned")),
                OrderEvent.event["state"].as_string().in_(("absent", "delivered")),
            )
            .order_by(OrderEvent.event["at"].as_string().desc(), OrderRow.number.desc())
            .limit(1)
        )
        if ref and not any(o["ref"] == ref for o in rows):
            rows.extend(read_orders(d, refs=[ref]))
    return rows
