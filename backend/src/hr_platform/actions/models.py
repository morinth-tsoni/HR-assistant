from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from hr_platform.database import Base


class HRAction(Base):
    __tablename__ = "hr_actions"
    __table_args__ = (
        UniqueConstraint("survey_id", "legacy_id", name="uq_action_survey_legacy"),
        ForeignKeyConstraint(["response_id", "survey_id"], ["survey_responses.id", "survey_responses.survey_id"], name="fk_action_response_survey", ondelete="RESTRICT"),
        ForeignKeyConstraint(["analysis_version_id", "survey_id"], ["survey_analysis_versions.id", "survey_analysis_versions.survey_id"], name="fk_action_version_survey", ondelete="RESTRICT"),
        CheckConstraint("status IN ('planned','in_progress','completed','cancelled')", name="ck_action_status"),
        CheckConstraint("revision >= 1", name="ck_action_revision"),
        CheckConstraint("(effect_state='not_assessed' AND observed_result='') OR (effect_state='observed' AND length(trim(observed_result))>0)", name="ck_action_effect"),
        CheckConstraint("(source_kind='survey' AND response_id IS NULL AND case_id IS NULL AND analysis_version_id IS NULL AND theme_id IS NULL) OR (source_kind='response' AND response_id IS NOT NULL AND case_id IS NOT NULL AND analysis_version_id IS NULL AND theme_id IS NULL) OR (source_kind='theme' AND response_id IS NULL AND case_id IS NULL AND analysis_version_id IS NOT NULL AND theme_id IS NOT NULL)", name="ck_action_source"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    survey_id: Mapped[str] = mapped_column(String(36), ForeignKey("surveys.id", ondelete="RESTRICT"), nullable=False, index=True)
    source_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    response_id: Mapped[str | None] = mapped_column(String(36), index=True)
    case_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("survey_cases.id", ondelete="RESTRICT"), index=True)
    analysis_version_id: Mapped[str | None] = mapped_column(String(36))
    theme_id: Mapped[str | None] = mapped_column(String(64))
    source_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    legacy_id: Mapped[str | None] = mapped_column(String(64))
    legacy_snapshot: Mapped[dict | None] = mapped_column(JSON)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    owner: Mapped[str | None] = mapped_column(String(120))
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    expected_result: Mapped[str] = mapped_column(Text, nullable=False, default="")
    effect_state: Mapped[str] = mapped_column(String(20), nullable=False, default="not_assessed")
    observed_result: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cancellation_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    updated_by_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    create_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))


class ActionEvent(Base):
    __tablename__ = "hr_action_events"
    __table_args__ = (UniqueConstraint("action_id", "revision", name="uq_action_event_revision"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    action_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_actions.id", ondelete="RESTRICT"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    command_id: Mapped[str | None] = mapped_column(String(36), unique=True)
    command_hash: Mapped[str | None] = mapped_column(String(64))
    actor_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
