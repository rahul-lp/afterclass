"""Persist the current countdown for each practice."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("practice_sessions", sa.Column("timer_state", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    op.drop_column("practice_sessions", "timer_state")
