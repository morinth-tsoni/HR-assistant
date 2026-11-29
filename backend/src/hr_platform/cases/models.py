from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from hr_platform.database import Base


class SurveyCase(Base):
    __tablename__ = "survey_cases"
    __table_args__ = (CheckConstraint("case_type IN ('onboarding', 'exit')", name="ck_case_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    case_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    person_name: Mapped[str] = mapped_column(String(120), nullable=False)
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    department: Mapped[str | None] = mapped_column(String(120))
    context: Mapped[str | None] = mapped_column(Text)
    responsible_hr_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))


class SurveyInvitation(Base):
    __tablename__ = "survey_invitations"
    __table_args__ = (
        UniqueConstraint("case_id", "survey_id", name="uq_invitation_case_survey"),
        UniqueConstraint("id", "survey_id", name="uq_invitation_id_survey"),
        UniqueConstraint("token_hash", name="uq_invitation_token_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    case_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("survey_cases.id", ondelete="RESTRICT"), nullable=True, index=True)
    survey_id: Mapped[str] = mapped_column(String(36), ForeignKey("surveys.id", ondelete="CASCADE"), nullable=False, index=True)
    department: Mapped[str | None] = mapped_column(String(120))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_hash: Mapped[str | None] = mapped_column(String(64))
    link_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    issued_by_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"))
    person_name_snapshot: Mapped[str | None] = mapped_column(String(120))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
