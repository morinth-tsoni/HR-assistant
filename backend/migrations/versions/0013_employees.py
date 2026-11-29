"""Employee directory and anonymous department snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "0013_employees"
down_revision = "0012_demo_showcase"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "employees",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("department", sa.String(120), nullable=False),
        sa.Column("position", sa.String(120)),
        sa.Column("hire_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("email = lower(email)", name="ck_employee_email"),
        sa.CheckConstraint("status IN ('active','offboarding','inactive')", name="ck_employee_status"),
    )
    for table in ("survey_responses", "survey_invitations"):
        op.add_column(table, sa.Column("department", sa.String(120)))

    op.add_column("survey_invitations", sa.Column("issued_at", sa.DateTime(timezone=True)))
    unlink_history()


def downgrade():
    op.drop_column("survey_invitations", "issued_at")
    with op.batch_alter_table("survey_responses") as batch:
        batch.add_column(sa.Column("invitation_id", sa.String(36)))
        batch.create_unique_constraint("uq_response_invitation", ["invitation_id"])
        batch.create_foreign_key(
            "fk_response_invitation_survey",
            "survey_invitations",
            ["invitation_id", "survey_id"],
            ["id", "survey_id"],
            ondelete="RESTRICT",
        )
    for table in ("survey_responses", "survey_invitations"):
        op.drop_column(table, "department")
    op.drop_table("employees")


def scrub(value):
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {
            key: None
            if key in {"invitation_id", "person_name", "person_name_snapshot", "case_id"}
            else scrub(item)
            for key, item in value.items()
        }
    return value


def unlink_history():
    db = op.get_bind()
    meta = sa.MetaData()

    def table(name):
        return sa.Table(name, meta, autoload_with=db)

    actions = table("hr_actions")
    events = table("hr_action_events")
    surveys = table("surveys")
    for row in db.execute(
        sa.select(actions.c.id, surveys.c.title)
        .join(surveys, surveys.c.id == actions.c.survey_id)
        .where(actions.c.source_kind == "response")
    ).all():
        values = dict(
            source_kind="survey",
            source_snapshot={"kind": "survey", "survey_title": row.title},
            response_id=None,
            case_id=None,
        )
        db.execute(actions.update().where(actions.c.id == row.id).values(**values))
        for event in db.execute(
            sa.select(events.c.id, events.c.snapshot).where(events.c.action_id == row.id)
        ):
            db.execute(
                events.update().where(events.c.id == event.id).values(snapshot={**event.snapshot, **values})
            )
    for name, column in (
        ("hr_actions", "source_snapshot"),
        ("hr_action_events", "snapshot"),
        ("survey_analysis_versions", "snapshot"),
        ("ai_jobs", "snapshot"),
    ):
        t = table(name)
        for ident, value in db.execute(sa.select(t.c.id, t.c[column])):
            clean = scrub(value)
            if value != clean:
                db.execute(t.update().where(t.c.id == ident).values({column: clean}))
    op.execute("UPDATE surveys SET participation_notice=NULL WHERE collection_kind='personal'")
    op.execute(
        "UPDATE survey_invitations SET completed_at=CAST(completed_at AS DATE) WHERE completed_at IS NOT NULL"
        if db.dialect.name == "postgresql"
        else "UPDATE survey_invitations SET completed_at=date(completed_at) WHERE completed_at IS NOT NULL"
    )
    with op.batch_alter_table("survey_responses") as batch:
        batch.drop_constraint("fk_response_invitation_survey", type_="foreignkey")
        batch.drop_constraint("uq_response_invitation", type_="unique")
        batch.drop_column("invitation_id")
