"""Add Discover results without changing or deleting existing verdict records."""

import sqlalchemy as sa
from alembic import op

revision = "002"
down_revision = "001"


def upgrade() -> None:
    op.add_column("runs", sa.Column("discovery", sa.JSON, nullable=True))


def downgrade() -> None:
    op.drop_column("runs", "discovery")
