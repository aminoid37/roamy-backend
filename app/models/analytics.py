from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PackageEvent(Base):
    __tablename__ = "package_events"
    __table_args__ = (
        Index("ix_package_events_pkg_type", "package_id", "event_type"),
        Index("ix_package_events_dep", "departure_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey("packages.id", ondelete="CASCADE"), index=True)
    departure_id: Mapped[int | None] = mapped_column(ForeignKey("departures.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(30))  # VIEW, ENQUIRY
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    package = relationship("Package", backref="events")
    departure = relationship("Departure", backref="events")
