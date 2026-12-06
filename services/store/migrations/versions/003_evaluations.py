"""Retain immutable scored inputs for owner-scoped revisions and replay."""

import sqlalchemy as sa
from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_evaluations",
        sa.Column("run_id", sa.String(60), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("run_evaluations")
