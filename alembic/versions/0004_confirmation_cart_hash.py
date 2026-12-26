import sqlalchemy as sa
from alembic import op

revision = "0004_confirmation_cart_hash"
down_revision = "0003_order_confirmations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("order_confirmations", sa.Column("cart_hash", sa.String(64), nullable=True))
    op.execute(
        "UPDATE order_confirmations SET cart_hash = "
        "'0000000000000000000000000000000000000000000000000000000000000000' "
        "WHERE cart_hash IS NULL"
    )
    op.alter_column("order_confirmations", "cart_hash", nullable=False)


def downgrade():
    op.drop_column("order_confirmations", "cart_hash")
