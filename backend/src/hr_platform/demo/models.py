from datetime import UTC, date, datetime
from sqlalchemy import Date, DateTime, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column
from hr_platform.database import Base


class DemoDataset(Base):
    __tablename__ = "demo_datasets"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    anchor_date: Mapped[date] = mapped_column(Date, nullable=False)
    installed_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("hr_users.id", ondelete="RESTRICT"), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
