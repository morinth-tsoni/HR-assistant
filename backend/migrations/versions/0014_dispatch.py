import sqlalchemy as sa
from alembic import op

revision = "0014_dispatch"
down_revision = "0013_employees"
branch_labels = depends_on = None


def upgrade():
    rules = op.create_table(
        "automation_rules",
        sa.Column("id", sa.String(16), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("departments", sa.JSON(), nullable=False),
        sa.Column("survey_id", sa.String(36), sa.ForeignKey("surveys.id", ondelete="SET NULL")),
    )
    op.bulk_insert(
        rules, [dict(id=k, enabled=False, departments=[]) for k in ("day7", "day30", "monthly", "exit")]
    )
    op.create_table(
        "dispatch_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("rule_id", sa.String(16), nullable=False),
        sa.Column("recipient", sa.String(254), nullable=False),
        sa.Column("period", sa.String(40), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("rule_id", "recipient", "period", name="uq_dispatch_period"),
    )
    op.create_index("ix_dispatch_logs_created_at", "dispatch_logs", ["created_at"])
    op.add_column("employees", sa.Column("exit_event", sa.String(36)))
    with op.batch_alter_table("survey_invitations") as b:
        b.alter_column("case_id", existing_type=sa.String(36), nullable=True)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM survey_invitations WHERE case_id IS NULL")):
        raise RuntimeError("Directory invitations exist; a downgrade requires restoring a backup")
    with op.batch_alter_table("survey_invitations") as b:
        b.alter_column("case_id", existing_type=sa.String(36), nullable=False)
    op.drop_column("employees", "exit_event")
    op.drop_table("dispatch_logs")
    op.drop_table("automation_rules")
