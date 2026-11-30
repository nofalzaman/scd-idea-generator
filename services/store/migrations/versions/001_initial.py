"""Initial schema, frozen independently of the live ORM models."""

import sqlalchemy as sa
from alembic import op

revision = "001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(60), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(60), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.String(60), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
    )
    op.create_table(
        "ideas",
        sa.Column("id", sa.String(60), primary_key=True),
        sa.Column("user_id", sa.String(60), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ideas_user_id", "ideas", ["user_id"])
    op.create_table(
        "idea_versions",
        sa.Column("idea_id", sa.String(60), sa.ForeignKey("ideas.id"), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("input", sa.JSON, nullable=False),
        sa.Column("verdict", sa.JSON),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.String(60), primary_key=True),
        sa.Column("user_id", sa.String(60), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idea_id", sa.String(60), sa.ForeignKey("ideas.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("input", sa.JSON, nullable=False),
        sa.Column("result", sa.JSON),
        sa.Column("error", sa.Text),
        sa.Column("pending", sa.JSON),
        sa.Column("next_sequence", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_runs_user_id", "runs", ["user_id"])
    op.create_table(
        "run_events",
        sa.Column("run_id", sa.String(60), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("sequence", sa.Integer, primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_table(
        "approvals",
        sa.Column("run_id", sa.String(60), sa.ForeignKey("runs.id"), primary_key=True),
        sa.Column("request_id", sa.String(60), primary_key=True),
        sa.Column("action", sa.JSON, nullable=False),
        sa.Column("decision", sa.Boolean),
    )
    op.create_table(
        "conversations",
        sa.Column("idea_id", sa.String(60), sa.ForeignKey("ideas.id"), primary_key=True),
        sa.Column("turns", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    for table in (
        "conversations",
        "approvals",
        "run_events",
        "runs",
        "idea_versions",
        "ideas",
        "profiles",
        "sessions",
        "users",
    ):
        op.drop_table(table)
