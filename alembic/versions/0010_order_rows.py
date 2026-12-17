"""Move per-depot arrays to indexed orders and separate, versioned events."""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"


def upgrade():
    op.add_column(
        "depots", sa.Column("next_order", sa.Integer, nullable=False, server_default="1001")
    )
    orders = op.create_table(
        "depot_orders",
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("ref", sa.String(32), primary_key=True),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("customer", sa.String(32), nullable=False),
        sa.Column("key", sa.String(36), nullable=False),
        sa.Column("driver", sa.String(32)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("details", sa.JSON, nullable=False),
        sa.UniqueConstraint("depot", "customer", "key"),
        sa.UniqueConstraint("depot", "number"),
    )
    op.create_index("ix_order_work", "depot_orders", ["depot", "driver", "state"])
    op.create_index("ix_order_queue", "depot_orders", ["depot", "state"])
    events = op.create_table(
        "depot_order_events",
        sa.Column("depot", sa.String(36), primary_key=True),
        sa.Column("ref", sa.String(32), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("event", sa.JSON, nullable=False),
        sa.ForeignKeyConstraint(["depot", "ref"], ["depot_orders.depot", "depot_orders.ref"]),
    )
    db = op.get_bind()
    fields = ("ref", "customer", "key", "driver", "state", "version")
    for depot, rows in db.execute(sa.text("SELECT id, orders FROM depots")).all():
        number = 1001
        for o in rows:
            if not o["events"] or o["version"] != len(o["events"]):
                raise ValueError("Cannot migrate inconsistent history")
            db.execute(
                orders.insert().values(
                    depot=depot,
                    number=number,
                    **{k: o.get(k) for k in fields},
                    details={k: v for k, v in o.items() if k not in fields and k != "events"},
                )
            )
            db.execute(
                events.insert(),
                [
                    dict(depot=depot, ref=o["ref"], version=i, event=e)
                    for i, e in enumerate(o["events"], 1)
                ],
            )
            number += 1
        db.execute(
            sa.text("UPDATE depots SET next_order=:n WHERE id=:id"), dict(n=number, id=depot)
        )
    op.drop_column("depots", "orders")


def downgrade():
    db = op.get_bind()
    op.add_column("depots", sa.Column("orders", sa.JSON, nullable=False, server_default="[]"))
    db.execute(
        sa.text("""
      UPDATE depots d SET orders=COALESCE((
        SELECT json_agg((o.details::jsonb || (to_jsonb(o)-'details'-'depot'-'number'-'driver')
          || CASE WHEN o.driver IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('driver',o.driver) END
          || jsonb_build_object('events',(SELECT json_agg(e.event ORDER BY e.version)
          FROM depot_order_events e WHERE e.depot=o.depot AND e.ref=o.ref))) ORDER BY o.number)
        FROM depot_orders o WHERE o.depot=d.id), '[]'::json)
    """)
    )
    op.alter_column("depots", "orders", server_default=None)
    op.drop_table("depot_order_events")
    op.drop_table("depot_orders")
    op.drop_column("depots", "next_order")
