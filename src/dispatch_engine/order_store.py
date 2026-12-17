"""Depot-scoped order rows and immutable event history."""

from sqlalchemy import (
    JSON,
    Boolean,
    false,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    String,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, object_session
from .storage import Base


class OrderRow(Base):
    __tablename__ = "depot_orders"
    depot: Mapped[str] = mapped_column(ForeignKey("depots.id"), primary_key=True)
    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    number: Mapped[int]
    customer: Mapped[str] = mapped_column(String(32))
    key: Mapped[str] = mapped_column(String(36))
    driver: Mapped[str | None] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(16))
    version: Mapped[int]
    handover_pending: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    handover_disputed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    details: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        UniqueConstraint("depot", "customer", "key"),
        UniqueConstraint("depot", "number"),
        Index("ix_order_work", "depot", "driver", "state"),
        Index("ix_order_queue", "depot", "state"),
        Index("ix_order_customer_number", "depot", "customer", "number"),
        Index("ix_order_state_number", "depot", "state", "number"),
        Index("ix_order_handover", "depot", "handover_pending"),
        Index("ix_order_disputed", "depot", "handover_disputed"),
    )


class OrderEvent(Base):
    __tablename__ = "depot_order_events"
    depot: Mapped[str] = mapped_column(String(36), primary_key=True)
    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    event: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["depot", "ref"], ["depot_orders.depot", "depot_orders.ref"]),
    )


def read_orders(
    d,
    actor=None,
    active=False,
    *,
    criterion=None,
    refs=None,
    driver=None,
    states=None,
    before=None,
    limit=None,
    newest=False,
):
    from .order_queries import scoped

    query = scoped(d.id, actor)
    if active:
        query = query.where(OrderRow.state.not_in(("delivered", "cancelled", "returned")))
    if criterion is not None:
        query = query.where(criterion)
    if refs is not None:
        query = query.where(OrderRow.ref.in_(refs))
    if driver is not None:
        query = query.where(OrderRow.driver == driver)
    if states is not None:
        query = query.where(OrderRow.state.in_(states))
    if before is not None:
        query = query.where(OrderRow.number < before)
    ordering = OrderRow.number.desc() if newest else OrderRow.number.asc()
    if limit is not None:
        # Limit order rows before joining events so a long history cannot split a page.
        page = query.with_only_columns(OrderRow.ref).order_by(ordering).limit(limit)
        query = query.where(OrderRow.ref.in_(page))
    stmt = query.add_columns(OrderEvent).join(OrderEvent).order_by(ordering, OrderEvent.version)
    rows = {}
    for row, event in object_session(d).execute(stmt):
        if row.ref not in rows:
            rows[row.ref] = dict(
                row.details,
                ref=row.ref,
                customer=row.customer,
                key=row.key,
                state=row.state,
                version=row.version,
                events=[],
            )
            if row.driver:
                rows[row.ref]["driver"] = row.driver
        rows[row.ref]["events"].append(event.event)
    return list(rows.values())


def persist(d, orders):
    s = object_session(d)
    for o in orders:
        row = s.get(OrderRow, (d.id, o["ref"]))
        if row and row.version == o["version"]:
            continue
        if o["state"] == "delivered" and (not row or row.state != "delivered"):
            from .order_queries import count_delivery

            count_delivery(s, d.id, o)
        if o["version"] != (row.version if row else 0) + 1 or len(o["events"]) != o["version"]:
            raise ValueError("Nonconsecutive order event")
        if not row:
            row = OrderRow(
                depot=d.id, ref=o["ref"], number=d.next_order, customer=o["customer"], key=o["key"]
            )
            d.next_order += 1
            s.add(row)
        row.state, row.driver, row.version = o["state"], o.get("driver"), o["version"]
        row.handover_pending = o["state"] == "delivered" and o.get("payment") == "cash"
        row.details = {
            k: v
            for k, v in o.items()
            if k not in ("ref", "customer", "key", "state", "driver", "version", "events")
        }
        s.flush()
        s.add(OrderEvent(depot=d.id, ref=row.ref, version=row.version, event=o["events"][-1]))


def has_open_stops(d, driver):
    return (
        object_session(d).scalar(
            select(OrderRow.ref)
            .where(
                OrderRow.depot == d.id,
                OrderRow.driver == driver,
                OrderRow.state.in_(("assigned", "absent", "returning")),
            )
            .limit(1)
        )
        is not None
    )
