"""Retain the selected template identity/version without rewriting questionnaires."""
from alembic import op
import sqlalchemy as sa

revision = "0006_template_origin"
down_revision = "0005_product_foundation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("surveys", sa.Column("template_id", sa.String(64), nullable=True))
    op.add_column("surveys", sa.Column("template_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("surveys", "template_version")
    op.drop_column("surveys", "template_id")
