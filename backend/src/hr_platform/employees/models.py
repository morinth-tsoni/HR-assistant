from datetime import UTC, date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import CheckConstraint, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from hr_platform.database import Base


def local_day():
    return datetime.now(ZoneInfo("Asia/Almaty")).date()


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="ck_employee_email"),
        CheckConstraint("status IN ('active','offboarding','inactive')", name="ck_employee_status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    full_name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    department: Mapped[str] = mapped_column(String(120))
    position: Mapped[str | None] = mapped_column(String(120))
    hire_date: Mapped[date]
    exit_event: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )

    def segment(self, day=None):
        if self.status == "offboarding":
            return "exit"
        if self.status == "active":
            return "onboarding" if ((day or local_day()) - self.hire_date).days < 90 else "team"
        return None
