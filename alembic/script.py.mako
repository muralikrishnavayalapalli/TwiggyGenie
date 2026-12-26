"""%%(message)s"""
from alembic import op
import sqlalchemy as sa
%%(imports)s

revision = %%(repr(up_revision))s
down_revision = %%(repr(down_revision))s
branch_labels = %%(repr(branch_labels))s
depends_on = %%(repr(depends_on))s


def upgrade():
    %%(upgrades)s


def downgrade():
    %%(downgrades)s
