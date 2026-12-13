"""Optional workshop date and local mentor avatar."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("learning_programmes", sa.Column("held_on", sa.Date(), nullable=True))
    op.add_column("learning_programmes", sa.Column("instructor_avatar", sa.String(80), nullable=True))


def downgrade() -> None:
    op.drop_column("learning_programmes", "instructor_avatar")
    op.drop_column("learning_programmes", "held_on")
