from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class AIReceptionistIntegration(Base, TimestampMixin):
    """Stores masked/encrypted external AI Receptionist provider configuration in MySQL."""

    __tablename__ = "ai_receptionist_integrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_name: Mapped[str] = mapped_column(String(60), unique=True, index=True, default="callzen")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    api_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    auth_type: Mapped[str] = mapped_column(String(40), default="unconfigured")
    api_credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_credentials_hint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    webhook_callback_path: Mapped[str] = mapped_column(
        String(255), default="/api/v1/ai-receptionist/webhook/callzen"
    )
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_secret_hint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    voice_protocol: Mapped[str] = mapped_column(String(60), default="unconfigured")
    connection_status: Mapped[str] = mapped_column(String(40), default="NOT_CONFIGURED")
    last_successful_connection_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class AIReceptionistSession(Base, TimestampMixin):
    """Tracks non-sensitive AI Receptionist session lifecycle metadata in MySQL."""

    __tablename__ = "ai_receptionist_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_token: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    provider_name: Mapped[str] = mapped_column(String(60), default="callzen", index=True)
    external_session_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(30), default="web")
    customer_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(40), default="LOCAL_FOUNDATION", index=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AIReceptionistWebhookEvent(Base):
    """Audit and processing log for external provider webhook deliveries."""

    __tablename__ = "ai_receptionist_webhook_events"
    __table_args__ = (
        UniqueConstraint("provider_name", "external_event_id", name="uq_ai_webhooks_provider_event_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_name: Mapped[str] = mapped_column(String(60), default="callzen", index=True)
    external_event_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(100), default="UNSPECIFIED")
    signature_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_status: Mapped[str] = mapped_column(String(40), default="REJECTED_UNCONFIGURED")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    received_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), index=True
    )
