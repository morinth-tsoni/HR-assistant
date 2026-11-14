"""Installation provenance for the fictional company; no user data is rewritten."""
from alembic import op
import sqlalchemy as sa
revision = "0012_demo_showcase"
down_revision = "0011_survey_series"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("demo_datasets",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("anchor_date", sa.Date(), nullable=False),
        sa.Column("installed_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table("demo_datasets")
