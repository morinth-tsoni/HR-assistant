"""Add action plans, manual demo categories and a persistent storage mode marker."""

from alembic import op
import sqlalchemy as sa

from hr_platform.settings import get_data_mode


revision = "0004_reports_and_demo"
down_revision = "0003_public_collection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if get_data_mode() == "demo" and not op.get_context().as_sql:
        for table in ("hr_users", "surveys", "survey_responses"):
            if op.get_bind().scalar(sa.text(f"SELECT COUNT(*) FROM {table}")):
                raise RuntimeError("Demo mode must be provisioned in an empty separate database")
    op.add_column("surveys", sa.Column("action_plan", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    op.add_column("surveys", sa.Column("actions_revision", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("surveys", sa.Column("actions_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("survey_responses", sa.Column("is_generated_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("survey_responses", sa.Column("comment_categories", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    marker = op.create_table(
        "instance_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data_mode", sa.String(16), nullable=False),
        sa.CheckConstraint("data_mode IN ('standard', 'demo')", name="ck_instance_data_mode"),
    )
    op.bulk_insert(marker, [{"id": 1, "data_mode": get_data_mode()}])


def downgrade() -> None:
    op.drop_table("instance_settings")
    op.drop_column("survey_responses", "comment_categories")
    op.drop_column("survey_responses", "is_generated_demo")
    op.drop_column("surveys", "actions_updated_at")
    op.drop_column("surveys", "actions_revision")
    op.drop_column("surveys", "action_plan")
