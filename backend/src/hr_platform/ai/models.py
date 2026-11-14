from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from hr_platform.database import Base

ACTIVE_STATES = ("queued", "running", "retry_wait")


class AIJob(Base):
    __tablename__ = "ai_jobs"
    __table_args__ = (
        CheckConstraint("kind IN ('questions','analysis')", name="ck_ai_job_kind"),
        CheckConstraint("language IN ('ru','kk')", name="ck_ai_job_language"),
        CheckConstraint("state IN ('queued','running','retry_wait','succeeded','failed','stale')", name="ck_ai_job_state"),
        CheckConstraint("attempts BETWEEN 0 AND 3", name="ck_ai_job_attempts"),
        Index("uq_ai_job_active", "survey_id", "kind", unique=True, postgresql_where=text("state IN ('queued','running','retry_wait')"), sqlite_where=text("state IN ('queued','running','retry_wait')")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    survey_id: Mapped[str] = mapped_column(String(36), ForeignKey("surveys.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(2))
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    command_hash: Mapped[str] = mapped_column(String(64))
    survey_revision: Mapped[int] = mapped_column(Integer)
    source_fingerprint: Mapped[str | None] = mapped_column(String(64))
    input_fingerprint: Mapped[str] = mapped_column(String(64))
    basis: Mapped[dict] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
    response_map: Mapped[dict] = mapped_column(JSON)
    prompt_version: Mapped[str] = mapped_column(String(40))
    prompt_signature: Mapped[str] = mapped_column(String(64))
    requested_model: Mapped[str] = mapped_column(String(100))
    expected_model: Mapped[str] = mapped_column(String(120))
    actual_model: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_token: Mapped[str | None] = mapped_column(String(36))
    result: Mapped[dict | None] = mapped_column(JSON)
    usage: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AIQueueGate(Base):
    __tablename__ = "ai_queue_gate"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    next_request_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_reason: Mapped[str | None] = mapped_column(String(50))
