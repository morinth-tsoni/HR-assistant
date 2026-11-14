"""Shared HR workspace, explicit administrators, draft revisions and named-case foundation."""

from alembic import op
import sqlalchemy as sa


revision = "0005_product_foundation"
down_revision = "0004_reports_and_demo"
branch_labels = None
depends_on = None


def change_author_fk(ondelete: str, *, upgrading: bool) -> None:
    sqlite = op.get_bind().dialect.name == "sqlite"
    old_name = "fk_surveys_created_by_id_hr_users" if sqlite or not upgrading else "surveys_created_by_id_fkey"
    new_name = "fk_surveys_created_by_id_hr_users" if sqlite or upgrading else "surveys_created_by_id_fkey"
    with op.batch_alter_table("surveys", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}) as batch:
        batch.drop_constraint(old_name, type_="foreignkey")
        batch.create_foreign_key(new_name, "hr_users", ["created_by_id"], ["id"], ondelete=ondelete)


def upgrade() -> None:
    op.add_column("hr_users", sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("surveys", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    change_author_fk("RESTRICT", upgrading=True)
    op.create_table(
        "survey_cases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_type", sa.String(20), nullable=False),
        sa.Column("person_name", sa.String(120), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("department", sa.String(120)),
        sa.Column("context", sa.Text()),
        sa.Column("responsible_hr_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT")),
        sa.Column("created_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("case_type IN ('onboarding', 'exit')", name="ck_case_type"),
    )
    op.create_index("ix_survey_cases_case_type", "survey_cases", ["case_type"])
    op.create_table(
        "survey_invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("survey_cases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("survey_id", sa.String(36), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64)),
        sa.Column("issued_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT")),
        sa.Column("person_name_snapshot", sa.String(120)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "survey_id", name="uq_invitation_case_survey"),
        sa.UniqueConstraint("id", "survey_id", name="uq_invitation_id_survey"),
        sa.UniqueConstraint("token_hash", name="uq_invitation_token_hash"),
    )
    op.create_index("ix_survey_invitations_case_id", "survey_invitations", ["case_id"])
    op.create_index("ix_survey_invitations_survey_id", "survey_invitations", ["survey_id"])
    with op.batch_alter_table("survey_responses") as batch:
        batch.add_column(sa.Column("invitation_id", sa.String(36), nullable=True))
        batch.create_unique_constraint("uq_response_invitation", ["invitation_id"])
        batch.create_foreign_key("fk_response_invitation_survey", "survey_invitations", ["invitation_id", "survey_id"], ["id", "survey_id"], ondelete="RESTRICT")


def downgrade() -> None:
    with op.batch_alter_table("survey_responses") as batch:
        batch.drop_constraint("fk_response_invitation_survey", type_="foreignkey")
        batch.drop_constraint("uq_response_invitation", type_="unique")
        batch.drop_column("invitation_id")
    op.drop_table("survey_invitations")
    op.drop_table("survey_cases")
    change_author_fk("CASCADE", upgrading=False)
    op.drop_column("surveys", "revision")
    op.drop_column("hr_users", "is_admin")
