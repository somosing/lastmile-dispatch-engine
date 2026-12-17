"""Separate tenant state and per-user access keys for the local demo."""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"


def upgrade():
    op.create_table(
        "depots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("orders", sa.JSON(), nullable=False),
    )
    op.create_table(
        "depot_accounts",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("name", sa.String(32), nullable=False),
    )


def downgrade():
    op.drop_table("depot_accounts")
    op.drop_table("depots")
