"""Link recall exchanges to the specific question they follow."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE recall_exchanges ADD COLUMN parent_id VARCHAR(36) REFERENCES recall_exchanges (id)")


def downgrade() -> None:
    op.drop_column("recall_exchanges", "parent_id")
