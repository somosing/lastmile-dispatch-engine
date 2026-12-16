"""Add delivery lifecycle records and event history."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "delivery_runs",
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("dispatch_batches.id"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("dispatch_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("delivery_runs.batch_id"), nullable=False),
        sa.Column("order_ref", sa.String(128), nullable=False),
        sa.Column("driver_id", sa.String(128), nullable=False),
        sa.Column("vehicle_id", sa.String(128), nullable=False),
        sa.Column("stop_number", sa.Integer(), nullable=False),
        sa.Column("address", sa.String(240)),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("grams", sa.Integer(), nullable=False),
        sa.Column("crates", sa.Integer(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("promised_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("planned_arrival_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retry_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("batch_id", "order_ref"),
    )
    for column in ("order_ref", "driver_id", "status"):
        op.create_index("ix_deliveries_" + column, "deliveries", [column])
    op.create_table(
        "delivery_events",
        sa.Column("delivery_id", sa.String(36), sa.ForeignKey("deliveries.id"), primary_key=True),
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("actor", sa.String(160), nullable=False),
        sa.Column("request_data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("delivery_id", "version"),
    )


def downgrade():
    op.drop_table("delivery_events")
    op.drop_table("deliveries")
    op.drop_table("delivery_runs")
