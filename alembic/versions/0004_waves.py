"""One isolated stock pool per demonstration wave."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "waves",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column("orders", sa.JSON(), nullable=False),
        sa.Column("batch_id", sa.String(36), sa.ForeignKey("dispatch_batches.id")),
    )


def downgrade():
    op.drop_table("waves")
