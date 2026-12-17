"""Organisation accounts, session revocation and identity audit events."""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"


def upgrade():
    op.create_table(
        "organisations",
        sa.Column("depot", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
    )
    op.create_table(
        "identities",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "depot", sa.String(36), sa.ForeignKey("organisations.depot"), nullable=False, index=True
        ),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("name", sa.String(32), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("admin", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("password_hash", sa.String(200), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("locked_until", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "identity_sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column(
            "identity", sa.String(36), sa.ForeignKey("identities.id"), nullable=False, index=True
        ),
        sa.Column("expires", sa.BigInteger(), nullable=False),
        sa.Column("seen", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "identity_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "depot", sa.String(36), sa.ForeignKey("organisations.depot"), nullable=False, index=True
        ),
        sa.Column("actor", sa.String(36), nullable=False),
        sa.Column("target", sa.String(36), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("at", sa.BigInteger(), nullable=False),
    )


def downgrade():
    op.drop_table("identity_events")
    op.drop_table("identity_sessions")
    op.drop_table("identities")
    op.drop_table("organisations")
