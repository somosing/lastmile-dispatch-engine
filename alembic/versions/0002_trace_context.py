"""Persist trace context across the durable queue boundary."""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('dispatch_batches', sa.Column('traceparent', sa.String(128), nullable=True))


def downgrade():
    op.drop_column('dispatch_batches', 'traceparent')
