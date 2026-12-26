import sqlalchemy as sa
from alembic import op

revision = "0003_order_confirmations"
down_revision = "0002_commerce"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "order_confirmations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("cart_total", sa.Integer(), nullable=False),
        sa.Column("cart_hash", sa.String(64), nullable=False),
        sa.Column("requires_budget_approval", sa.Boolean(), nullable=False),
        sa.Column("requires_high_value_approval", sa.Boolean(), nullable=False),
        sa.Column("budget_approved", sa.Boolean(), nullable=False),
        sa.Column("high_value_approved", sa.Boolean(), nullable=False),
        sa.Column("consumed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_order_confirmations_user_id", "order_confirmations", ["user_id"])


def downgrade():
    op.drop_table("order_confirmations")
