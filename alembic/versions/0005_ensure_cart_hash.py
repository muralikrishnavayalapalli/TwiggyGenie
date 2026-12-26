from alembic import op

revision = "0005_ensure_cart_hash"
down_revision = "0004_confirmation_cart_hash"
branch_labels = None
depends_on = None


def upgrade():
    # Databases created before cart_hash was added to 0003 do not have the column.
    # The all-zero default never matches a real cart, so old confirmations are rejected.
    op.execute(
        "ALTER TABLE order_confirmations ADD COLUMN IF NOT EXISTS "
        "cart_hash VARCHAR(64) NOT NULL DEFAULT repeat('0', 64)"
    )
    op.execute("ALTER TABLE order_confirmations ALTER COLUMN cart_hash DROP DEFAULT")


def downgrade():
    pass
