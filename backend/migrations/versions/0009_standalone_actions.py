"""Move legacy local action IDs into globally identified, auditable actions."""
from datetime import UTC, date, datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

from alembic import op
import sqlalchemy as sa

revision = "0009_standalone_actions"
down_revision = "0008_analysis_versions"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("survey_responses") as batch:
        batch.create_unique_constraint("uq_response_id_survey", ["id", "survey_id"])
    with op.batch_alter_table("survey_analysis_versions") as batch:
        batch.create_unique_constraint("uq_analysis_id_survey", ["id", "survey_id"])
    op.create_table("hr_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("survey_id", sa.String(36), sa.ForeignKey("surveys.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_kind", sa.String(16), nullable=False),
        sa.Column("response_id", sa.String(36)), sa.Column("case_id", sa.String(36), sa.ForeignKey("survey_cases.id", ondelete="RESTRICT")),
        sa.Column("analysis_version_id", sa.String(36)), sa.Column("theme_id", sa.String(64)),
        sa.Column("source_snapshot", sa.JSON(), nullable=False), sa.Column("legacy_id", sa.String(64)), sa.Column("legacy_snapshot", sa.JSON()),
        sa.Column("description", sa.Text(), nullable=False), sa.Column("owner", sa.String(120)), sa.Column("due_date", sa.Date()),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("expected_result", sa.Text(), nullable=False), sa.Column("effect_state", sa.String(20), nullable=False),
        sa.Column("observed_result", sa.Text(), nullable=False), sa.Column("cancellation_note", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)), sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT")),
        sa.Column("updated_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT")), sa.Column("create_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("survey_id", "legacy_id", name="uq_action_survey_legacy"),
        sa.ForeignKeyConstraint(["response_id", "survey_id"], ["survey_responses.id", "survey_responses.survey_id"], name="fk_action_response_survey", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["analysis_version_id", "survey_id"], ["survey_analysis_versions.id", "survey_analysis_versions.survey_id"], name="fk_action_version_survey", ondelete="RESTRICT"),
        sa.CheckConstraint("status IN ('planned','in_progress','completed','cancelled')", name="ck_action_status"),
        sa.CheckConstraint("revision >= 1", name="ck_action_revision"),
        sa.CheckConstraint("(effect_state='not_assessed' AND observed_result='') OR (effect_state='observed' AND length(trim(observed_result))>0)", name="ck_action_effect"),
        sa.CheckConstraint("(source_kind='survey' AND response_id IS NULL AND case_id IS NULL AND analysis_version_id IS NULL AND theme_id IS NULL) OR (source_kind='response' AND response_id IS NOT NULL AND case_id IS NOT NULL AND analysis_version_id IS NULL AND theme_id IS NULL) OR (source_kind='theme' AND response_id IS NULL AND case_id IS NULL AND analysis_version_id IS NOT NULL AND theme_id IS NOT NULL)", name="ck_action_source"))
    for name in ("survey_id", "response_id", "case_id", "due_date"):
        op.create_index("ix_hr_actions_" + name, "hr_actions", [name])
    op.create_table("hr_action_events",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("action_id", sa.String(36), sa.ForeignKey("hr_actions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False), sa.Column("command_id", sa.String(36), unique=True), sa.Column("command_hash", sa.String(64)),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT")), sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("action_id", "revision", name="uq_action_event_revision"))
    op.create_index("ix_hr_action_events_action_id", "hr_action_events", ["action_id"])
    bind = op.get_bind()
    metadata = sa.MetaData()
    surveys = sa.Table("surveys", metadata, autoload_with=bind)
    actions = sa.Table("hr_actions", metadata, autoload_with=bind)
    events = sa.Table("hr_action_events", metadata, autoload_with=bind)
    now = datetime.now(UTC)
    for survey in bind.execute(sa.select(surveys)).mappings():
        if not isinstance(survey["action_plan"], list):
            raise RuntimeError("Legacy action plan must be a list; migration stopped without discarding it")
        for old in survey["action_plan"]:
            action_id = str(uuid5(NAMESPACE_URL, f"hr-action:{survey['id']}:{old['id']}"))
            row = dict(id=action_id, survey_id=survey["id"], source_kind="survey", response_id=None, case_id=None, analysis_version_id=None, theme_id=None,
                source_snapshot={"survey_title": survey["title"], "kind": "survey"}, legacy_id=old["id"], legacy_snapshot=old,
                description=old["description"], owner=old.get("owner"), due_date=date.fromisoformat(old["due_date"]) if old.get("due_date") else None,
                status="completed" if old.get("completed") else "planned", expected_result="", effect_state="not_assessed", observed_result="", cancellation_note="",
                completed_at=None, removed_at=None, revision=1, created_by_id=None, updated_by_id=None, create_hash=None, created_at=now, updated_at=now)
            bind.execute(actions.insert().values(**row))
            snapshot = {key: value.isoformat() if isinstance(value, (date, datetime)) else value for key, value in row.items() if key not in {"create_hash", "legacy_snapshot"}}
            bind.execute(events.insert().values(id=str(uuid4()), action_id=action_id, revision=1, command_id=None, command_hash=None, actor_id=None, kind="legacy_migrated", snapshot=snapshot, created_at=now))


def downgrade():
    op.drop_table("hr_action_events")
    op.drop_table("hr_actions")
    with op.batch_alter_table("survey_analysis_versions") as batch:
        batch.drop_constraint("uq_analysis_id_survey", type_="unique")
    with op.batch_alter_table("survey_responses") as batch:
        batch.drop_constraint("uq_response_id_survey", type_="unique")
