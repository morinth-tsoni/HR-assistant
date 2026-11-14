from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from hr_platform.database import Base


class SurveySeries(Base):
    __tablename__ = "survey_series"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    scenario: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    baseline: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))


class Survey(Base):
    __tablename__ = "surveys"
    __table_args__ = (CheckConstraint("collection_kind IN ('common', 'personal')", name="ck_survey_collection_kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    scenario: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    template_id: Mapped[str | None] = mapped_column(String(64))
    template_version: Mapped[int | None] = mapped_column(Integer)
    series_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("survey_series.id", ondelete="RESTRICT"), index=True)
    repeated_from_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("surveys.id", ondelete="RESTRICT"), index=True)
    repeat_command_hash: Mapped[str | None] = mapped_column(String(64))
    collection_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="common", server_default="common")
    participation_notice: Mapped[dict[str, str] | None] = mapped_column(JSON)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft", index=True)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    public_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_questions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    action_plan: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list, server_default=text("'[]'"))
    actions_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    actions_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


class SurveyResponse(Base):
    __tablename__ = "survey_responses"
    __table_args__ = (
        UniqueConstraint("invitation_id", name="uq_response_invitation"),
        UniqueConstraint("id", "survey_id", name="uq_response_id_survey"),
        ForeignKeyConstraint(["invitation_id", "survey_id"], ["survey_invitations.id", "survey_invitations.survey_id"], name="fk_response_invitation_survey", ondelete="RESTRICT"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    invitation_id: Mapped[str | None] = mapped_column(String(36))
    survey_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True
    )
    answers: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    is_generated_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    comment_categories: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class AnalysisVersion(Base):
    __tablename__ = "survey_analysis_versions"
    __table_args__ = (UniqueConstraint("survey_id", "revision", name="uq_analysis_survey_revision"), UniqueConstraint("id", "survey_id", name="uq_analysis_id_survey"))

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    survey_id: Mapped[str] = mapped_column(String(36), ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    themes: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
