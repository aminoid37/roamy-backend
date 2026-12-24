from datetime import datetime, timezone
from sqlalchemy import JSON, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class MessageLog(Base, TimestampMixin):
    __tablename__ = "message_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient: Mapped[str] = mapped_column(String(255), index=True)
    channel: Mapped[str] = mapped_column(String(30), default="SMS")  # SMS, EMAIL, WHATSAPP, INTERNAL
    message_type: Mapped[str] = mapped_column(String(60), index=True)  # HOLD_REMINDER_6H, AT_RISK_ALERT, GUARANTEED_NOTICE, etc.
    reference_id: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)  # e.g. "dep_12", "hold_5"
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="SENT", index=True)  # SENT, SKIPPED_QUIET_HOURS, FAILED
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
