"""Add immutable published questions and synthetic survey responses."""

from alembic import op
import sqlalchemy as sa


revision = "0003_public_collection"
down_revision = "0002_hr_access_and_surveys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode also supports the SQLite database used by migration tests.
    with op.batch_alter_table("surveys") as batch:
        batch.add_column(sa.Column("public_token", sa.String(64), nullable=True))
        batch.add_column(sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("published_questions", sa.JSON(), nullable=True))
        batch.create_unique_constraint("uq_surveys_public_token", ["public_token"])
    op.create_table(
        "survey_responses",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("survey_id", sa.String(36), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["survey_id"], ["surveys.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_survey_responses_survey_id", "survey_responses", ["survey_id"])


def downgrade() -> None:
    op.drop_index("ix_survey_responses_survey_id", table_name="survey_responses")
    op.drop_table("survey_responses")
    with op.batch_alter_table("surveys") as batch:
        batch.drop_constraint("uq_surveys_public_token", type_="unique")
        batch.drop_column("published_questions")
        batch.drop_column("closed_at")
        batch.drop_column("published_at")
        batch.drop_column("public_token")
