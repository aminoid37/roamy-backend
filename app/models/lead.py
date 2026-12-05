from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import LeadStatus


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    mobile: Mapped[str] = mapped_column(String(20), index=True)
    whatsapp: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    city: Mapped[str | None] = mapped_column(String(80), nullable=True)
    destination: Mapped[str | None] = mapped_column(String(120), nullable=True)
    travel_date: Mapped[str | None] = mapped_column(String(40), nullable=True)
    people_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vacation_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    budget: Mapped[str | None] = mapped_column(String(40), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="WEBSITE")
    utm: Mapped[dict] = mapped_column(JSON, default=dict)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)   # wizard answers, AI summary...
    status: Mapped[str] = mapped_column(String(20), default=LeadStatus.NEW, index=True)
    score: Mapped[str] = mapped_column(String(10), default="COLD")   # HOT | WARM | COLD
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    consent: Mapped[bool] = mapped_column(Boolean, default=False)


class LeadActivity(Base, TimestampMixin):
    __tablename__ = "lead_activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30), default="NOTE")  # NOTE | STATUS | CALL | WHATSAPP | SYSTEM
    text: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
