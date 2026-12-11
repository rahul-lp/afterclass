"""Label browser-scoped demo learners."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("learners", sa.Column("demo_profile", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("learners", "demo_profile")
