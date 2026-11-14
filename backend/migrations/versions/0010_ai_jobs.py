"""Durable synthetic AI proposals and queue interval/quota state."""
from datetime import UTC, datetime

from alembic import op
import sqlalchemy as sa

revision = "0010_ai_jobs"
down_revision = "0009_standalone_actions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("ai_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("survey_id", sa.String(36), sa.ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False), sa.Column("language", sa.String(2), nullable=False),
        sa.Column("created_by_id", sa.String(36), sa.ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("command_hash", sa.String(64), nullable=False), sa.Column("survey_revision", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64)), sa.Column("input_fingerprint", sa.String(64), nullable=False),
        sa.Column("basis", sa.JSON(), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False), sa.Column("response_map", sa.JSON(), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False), sa.Column("prompt_signature", sa.String(64), nullable=False),
        sa.Column("requested_model", sa.String(100), nullable=False), sa.Column("expected_model", sa.String(120), nullable=False), sa.Column("actual_model", sa.String(120)),
        sa.Column("state", sa.String(20), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False), sa.Column("lease_until", sa.DateTime(timezone=True)), sa.Column("attempt_token", sa.String(36)),
        sa.Column("result", sa.JSON()), sa.Column("usage", sa.JSON()), sa.Column("error_code", sa.String(50)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('questions','analysis')", name="ck_ai_job_kind"),
        sa.CheckConstraint("language IN ('ru','kk')", name="ck_ai_job_language"),
        sa.CheckConstraint("state IN ('queued','running','retry_wait','succeeded','failed','stale')", name="ck_ai_job_state"),
        sa.CheckConstraint("attempts BETWEEN 0 AND 3", name="ck_ai_job_attempts"))
    for column in ("survey_id", "state", "available_at"):
        op.create_index("ix_ai_jobs_" + column, "ai_jobs", [column])
    op.create_index("uq_ai_job_active", "ai_jobs", ["survey_id", "kind"], unique=True, postgresql_where=sa.text("state IN ('queued','running','retry_wait')"), sqlite_where=sa.text("state IN ('queued','running','retry_wait')"))
    table = op.create_table("ai_queue_gate", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("next_request_at", sa.DateTime(timezone=True), nullable=False), sa.Column("heartbeat_at", sa.DateTime(timezone=True)), sa.Column("paused_reason", sa.String(50)))
    op.bulk_insert(table, [{"id": 1, "next_request_at": datetime(1970, 1, 1, tzinfo=UTC)}])


def downgrade():
    op.drop_table("ai_jobs")
    op.drop_table("ai_queue_gate")
