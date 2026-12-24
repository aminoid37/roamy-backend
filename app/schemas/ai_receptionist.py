from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class IntegrationConfigUpdateIn(BaseModel):
    enabled: bool = False
    api_base_url: str | None = Field(None, max_length=500)
    auth_type: Literal["unconfigured", "bearer", "api_key_header", "basic", "custom"] = "unconfigured"
    voice_protocol: Literal["unconfigured", "webrtc", "websocket", "sip"] = "unconfigured"
    api_credentials: str | None = Field(None, max_length=2000)
    webhook_secret: str | None = Field(None, max_length=1000)
    clear_api_credentials: bool = False
    clear_webhook_secret: bool = False

    @field_validator("api_base_url")
    @classmethod
    def validate_base_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("API Base URL must start with https:// or http://")
        return cleaned.rstrip("/")


class IntegrationConfigMaskedOut(BaseModel):
    provider_name: str
    enabled: bool
    api_base_url: str
    auth_type: str
    has_api_credentials: bool
    api_credentials_masked: str | None = None
    webhook_callback_path: str
    has_webhook_secret: bool
    webhook_secret_masked: str | None = None
    voice_protocol: str
    connection_status: str
    last_successful_connection_at: datetime | None = None
    last_error: str | None = None
    updated_at: datetime | None = None
    required_documentation: list[str] = []


class ConnectionTestOut(BaseModel):
    ok: bool
    status: str
    message: str
    missing_materials: list[str] = []
    checked_at: datetime


class PublicIntegrationStatusOut(BaseModel):
    provider: str
    enabled: bool
    integration_ready: bool
    connection_status: str
    voice_protocol: str
    note: str


class SessionCreateIn(BaseModel):
    channel: Literal["web", "voice", "chat"] = "web"
    metadata: dict = {}


class SessionCreateOut(BaseModel):
    session_token: str
    provider: str
    status: str
    provider_ready: bool


class SessionTurnIn(BaseModel):
    user_message: str = Field(min_length=1, max_length=2000)
    channel: Literal["web", "voice", "chat"] = "web"
    turn_id: str | None = Field(None, max_length=80)
    context_summary: dict = {}


class SessionTurnOut(BaseModel):
    ok: bool
    duplicate: bool = False
    routed_to_provider: bool
    fallback_to_local: bool
    provider_status: str
    provider_message: str | None = None
    session_token: str
    session_status: str
    external_session_id: str | None = None
    provider_reply: dict | None = None


class SessionEndOut(BaseModel):
    session_token: str
    status: str
    ended_at: datetime | None = None


class WebhookEventOut(BaseModel):
    id: int
    provider_name: str
    external_event_id: str | None = None
    event_type: str
    signature_verified: bool
    processing_status: str
    error_message: str | None = None
    payload_summary: dict = {}
    received_at: datetime
