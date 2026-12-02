from alembic import op
import sqlalchemy as sa
revision='0001'
down_revision=None
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('dispatch_batches',sa.Column('id',sa.String(36),primary_key=True),sa.Column('key',sa.String(128),nullable=False,unique=True),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('correlation_id',sa.String(64),nullable=False),sa.Column('status',sa.String(16),nullable=False),sa.Column('payload',sa.JSON(),nullable=False),sa.Column('result',sa.JSON()),sa.Column('error',sa.Text()),sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('token',sa.String(36)),sa.Column('lease_until',sa.DateTime(timezone=True)),sa.Column('next_publish',sa.DateTime(timezone=True),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_dispatch_pending','dispatch_batches',['status','next_publish'])

def downgrade(): op.drop_table('dispatch_batches')
