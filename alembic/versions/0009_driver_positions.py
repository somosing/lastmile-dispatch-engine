"""Store only the latest voluntarily reported driver position."""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"


def upgrade():
    op.create_table(
        "driver_positions",
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("driver", sa.String(32), primary_key=True),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("accuracy", sa.Float(), nullable=False),
        sa.Column("received", sa.BigInteger(), nullable=False),
    )


def downgrade():
    op.drop_table("driver_positions")
