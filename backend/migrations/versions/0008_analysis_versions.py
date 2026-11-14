"""Add immutable manual analysis versions without rewriting legacy content."""
from alembic import op
import sqlalchemy as sa

revision = "0008_analysis_versions"
down_revision = "0007_personal_collection"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("survey_analysis_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("survey_id", sa.String(36), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("themes", sa.JSON(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.UniqueConstraint("survey_id", "revision", name="uq_analysis_survey_revision"))
    op.create_index("ix_survey_analysis_versions_survey_id", "survey_analysis_versions", ["survey_id"])


def downgrade():
    op.drop_table("survey_analysis_versions")
