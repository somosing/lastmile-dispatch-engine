"""Per-depot products and stock movements."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade():
    op.create_table(
        "products",
        sa.Column("depot_id", sa.String(36), sa.ForeignKey("depots.id"), primary_key=True),
        sa.Column("sku", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("category", sa.String(60), nullable=False),
        sa.Column("pack", sa.String(60), nullable=False),
        *[
            sa.Column(k, sa.Integer, nullable=False)
            for k in ("cents", "pfand", "grams", "available")
        ],
        sa.Column("held", sa.Integer, nullable=False),
        sa.CheckConstraint("available>=0 AND cents>=0 AND pfand>=0 AND grams>0"),
    )
    op.create_table(
        "inventory_moves",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("depot_id", sa.String(36), nullable=False),
        sa.Column("sku", sa.String(32), nullable=False),
        sa.Column("held_delta", sa.Integer, nullable=False),
        sa.Column("delta", sa.Integer, nullable=False),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("ref", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["depot_id", "sku"], ["products.depot_id", "products.sku"]),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("select count(*) from products")):
        raise RuntimeError("Restore a verified pre-upgrade backup to avoid losing inventory")
    op.drop_table("inventory_moves")
    op.drop_table("products")
