import sqlalchemy as sa
from alembic import op

revision = "0004_confirmation_cart_hash"
down_revision = "0003_order_confirmations"
branch_labels = None
depends_on = None


def upgrade():
    # Revision 0003 already creates cart_hash with the required constraints.
    pass


def downgrade():
    # Revision 0003 owns cart_hash, so this revision must not remove it.
    pass
