"""Depot planning rules and cash handovers."""

from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"


def upgrade():
    op.create_table(
        "depot_rules",
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("settings", sa.JSON, nullable=False),
    )
    op.create_table(
        "handovers",
        sa.Column("depot", sa.String(36), primary_key=True),
        sa.Column("ref", sa.String(32), primary_key=True),
        sa.Column("record", sa.JSON, nullable=False),
        sa.ForeignKeyConstraint(["depot", "ref"], ["depot_orders.depot", "depot_orders.ref"]),
    )


def downgrade():
    for table in ("handovers", "depot_rules"):
        if op.get_bind().scalar(sa.text(f"SELECT count(*) FROM {table}")):
            raise RuntimeError("Restore a verified backup to preserve operational records")
    op.drop_table("handovers")
    op.drop_table("depot_rules")
