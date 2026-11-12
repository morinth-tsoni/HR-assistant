"""Add HR users, revocable sessions, and draft surveys.

Revision ID: 0002_hr_access_and_surveys
Revises: 0001_bootstrap
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_hr_access_and_surveys"
down_revision = "0001_bootstrap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hr_users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_hr_users_email"),
    )
    op.create_table(
        "hr_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["hr_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_hr_sessions_token_hash"),
    )
    op.create_index("ix_hr_sessions_user_id", "hr_sessions", ["user_id"])
    op.create_index("ix_hr_sessions_expires_at", "hr_sessions", ["expires_at"])
    op.create_table(
        "surveys",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_by_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("scenario", sa.String(length=40), nullable=False),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("company_context", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["hr_users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_surveys_created_by_id", "surveys", ["created_by_id"])
    op.create_index("ix_surveys_scenario", "surveys", ["scenario"])
    op.create_index("ix_surveys_status", "surveys", ["status"])


def downgrade() -> None:
    op.drop_index("ix_surveys_status", table_name="surveys")
    op.drop_index("ix_surveys_scenario", table_name="surveys")
    op.drop_index("ix_surveys_created_by_id", table_name="surveys")
    op.drop_table("surveys")
    op.drop_index("ix_hr_sessions_expires_at", table_name="hr_sessions")
    op.drop_index("ix_hr_sessions_user_id", table_name="hr_sessions")
    op.drop_table("hr_sessions")
    op.drop_table("hr_users")