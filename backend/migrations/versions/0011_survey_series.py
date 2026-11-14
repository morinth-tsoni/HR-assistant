"""Frozen series cores and repeat provenance."""
from alembic import op
import sqlalchemy as sa

revision = "0011_survey_series"
down_revision = "0010_ai_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("survey_series",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scenario", sa.String(40), nullable=False),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("baseline", sa.JSON(), nullable=False),
        sa.Column("created_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    with op.batch_alter_table("surveys") as batch:
        batch.add_column(sa.Column("series_id", sa.String(36)))
        batch.add_column(sa.Column("repeated_from_id", sa.String(36)))
        batch.add_column(sa.Column("repeat_command_hash", sa.String(64)))
        batch.create_foreign_key("fk_survey_series", "survey_series", ["series_id"], ["id"], ondelete="RESTRICT")
        batch.create_foreign_key("fk_survey_repeat_parent", "surveys", ["repeated_from_id"], ["id"], ondelete="RESTRICT")
        batch.create_index("ix_surveys_series_id", ["series_id"])
        batch.create_index("ix_surveys_repeated_from_id", ["repeated_from_id"])


def downgrade():
    with op.batch_alter_table("surveys") as batch:
        batch.drop_index("ix_surveys_repeated_from_id")
        batch.drop_index("ix_surveys_series_id")
        batch.drop_constraint("fk_survey_repeat_parent", type_="foreignkey")
        batch.drop_constraint("fk_survey_series", type_="foreignkey")
        batch.drop_column("repeat_command_hash")
        batch.drop_column("repeated_from_id")
        batch.drop_column("series_id")
    op.drop_table("survey_series")
