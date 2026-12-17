"""Index paged order reads and backfill lifetime delivery counters."""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade():
    op.add_column(
        "depot_orders",
        sa.Column("handover_pending", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "depot_orders",
        sa.Column("handover_disputed", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_order_disputed", "depot_orders", ["depot", "handover_disputed"])
    op.create_index("ix_order_handover", "depot_orders", ["depot", "handover_pending"])
    op.create_index("ix_order_customer_number", "depot_orders", ["depot", "customer", "number"])
    op.create_index("ix_order_state_number", "depot_orders", ["depot", "state", "number"])
    totals = op.create_table(
        "depot_delivery_totals",
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("delivered", sa.Integer, nullable=False),
        sa.Column("on_time", sa.Integer, nullable=False),
    )
    orders = sa.table(
        "depot_orders",
        sa.column("depot"),
        sa.column("ref"),
        sa.column("state"),
        sa.column("details", sa.JSON),
        sa.column("handover_pending", sa.Boolean),
        sa.column("handover_disputed", sa.Boolean),
    )
    events = sa.table(
        "depot_order_events", sa.column("depot"), sa.column("ref"), sa.column("event", sa.JSON)
    )
    handovers = sa.table("handovers", sa.column("depot"), sa.column("ref"))
    op.execute(
        orders.update()
        .where(
            orders.c.state == "delivered",
            orders.c.details["payment"].as_string() == "cash",
            ~sa.exists(
                sa.select(handovers.c.ref).where(
                    handovers.c.depot == orders.c.depot, handovers.c.ref == orders.c.ref
                )
            ),
        )
        .values(handover_pending=True)
    )
    # Existing unmatched counts must remain visible after they leave the recent window.
    handovers.append_column(sa.column("record", sa.JSON))
    op.execute(
        orders.update()
        .where(
            sa.exists(
                sa.select(handovers.c.ref).where(
                    handovers.c.depot == orders.c.depot,
                    handovers.c.ref == orders.c.ref,
                    handovers.c.record["matched"].as_boolean().is_(False),
                )
            )
        )
        .values(handover_disputed=True)
    )
    on_time = sa.cast(events.c.event["at"].as_string(), sa.DateTime(timezone=True)) <= sa.cast(
        orders.c.details["due"].as_string(), sa.DateTime(timezone=True)
    )
    rows = (
        op.get_bind()
        .execute(
            sa.select(orders.c.depot, sa.func.count(), sa.func.count().filter(on_time))
            .select_from(
                orders.join(
                    events, sa.and_(orders.c.depot == events.c.depot, orders.c.ref == events.c.ref)
                )
            )
            .where(
                orders.c.state == "delivered", events.c.event["state"].as_string() == "delivered"
            )
            .group_by(orders.c.depot)
        )
        .all()
    )
    if rows:
        op.bulk_insert(totals, [dict(depot=d, delivered=n, on_time=t) for d, n, t in rows])


def downgrade():
    op.drop_table("depot_delivery_totals")
    op.drop_index("ix_order_handover", table_name="depot_orders")
    op.drop_column("depot_orders", "handover_pending")
    op.drop_index("ix_order_disputed", table_name="depot_orders")
    op.drop_column("depot_orders", "handover_disputed")
    op.drop_index("ix_order_state_number", table_name="depot_orders")
    op.drop_index("ix_order_customer_number", table_name="depot_orders")
