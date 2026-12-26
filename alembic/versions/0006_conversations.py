import sqlalchemy as sa
from alembic import op

revision = "0006_conversations"
down_revision = "0005_ensure_cart_hash"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("state", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("conversations")
