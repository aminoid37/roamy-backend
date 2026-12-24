"""
AI Receptionist Integration Service (Phase 1 Pipeline Wiring).
Manages provider configuration, masked/encrypted credential storage, internal session lifecycle,
turn dispatch routing, race-safe webhook deduplication, and honest readiness checks.
"""
from datetime import datetime, timedelta, timezone
import logging
import secrets
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.exceptions.errors import ConflictError, ForbiddenError, NotFoundError, UnauthorizedError
from app.models.ai_receptionist import (
    AIReceptionistIntegration,
    AIReceptionistSession,
    AIReceptionistWebhookEvent,
)
from app.services.ai_receptionist.provider_adapter import (
    CallzenPlaceholderAdapter,
    ProviderNotConfiguredError,
)
from app.services.ai_receptionist.secret_vault import (
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)

logger = logging.getLogger("roamy_vibes.ai_receptionist")

SESSION_TTL_HOURS = 24
ALLOWED_SESSION_META_KEYS = {
    "pathname",
    "trip_type",
    "selected_package_slug",
    "locale",
    "channel",
    "last_intent",
}


class AIReceptionistIntegrationService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.adapter = CallzenPlaceholderAdapter()

    def get_or_create_config(self, provider_name: str = "callzen") -> AIReceptionistIntegration:
        row = self.db.scalar(
            select(AIReceptionistIntegration).where(
                AIReceptionistIntegration.provider_name == provider_name
            )
        )
        if not row:
            row = AIReceptionistIntegration(
                provider_name=provider_name,
                enabled=False,
                auth_type="unconfigured",
                webhook_callback_path=f"{self.settings.api_v1_prefix}/ai-receptionist/webhook/{provider_name}",
                voice_protocol="unconfigured",
                connection_status="NOT_CONFIGURED",
            )
            self.db.add(row)
            self.db.commit()
            self.db.refresh(row)
        return row

    def serialize_masked_config(self, row: AIReceptionistIntegration) -> dict:
        return {
            "provider_name": row.provider_name,
            "enabled": bool(row.enabled),
            "api_base_url": row.api_base_url or "",
            "auth_type": row.auth_type or "unconfigured",
            "has_api_credentials": bool(row.api_credentials_encrypted),
            "api_credentials_masked": row.api_credentials_hint,
            "webhook_callback_path": row.webhook_callback_path,
            "has_webhook_secret": bool(row.webhook_secret_encrypted),
            "webhook_secret_masked": row.webhook_secret_hint,
            "voice_protocol": row.voice_protocol or "unconfigured",
            "connection_status": row.connection_status or "NOT_CONFIGURED",
            "last_successful_connection_at": row.last_successful_connection_at,
            "last_error": row.last_error,
            "updated_at": row.updated_at,
            "required_documentation": self.adapter.get_required_documentation_checklist(),
        }

    def get_public_status(self) -> dict:
        row = self.get_or_create_config("callzen")
        return {
            "provider": row.provider_name,
            "enabled": bool(row.enabled),
            "integration_ready": False,
            "connection_status": row.connection_status or "NOT_CONFIGURED",
            "voice_protocol": row.voice_protocol or "unconfigured",
            "note": (
                "AI Receptionist external provider bridge is awaiting official Callzen API, "
                "webhook, and voice protocol documentation; local Roamy Vibes travel assistance remains active."
            ),
        }

    def update_config(self, payload, *, admin_user_id: int) -> dict:
        row = self.get_or_create_config("callzen")
        secret_key = self.settings.secret_key

        row.enabled = bool(payload.enabled)
        row.api_base_url = payload.api_base_url.strip() if payload.api_base_url else None
        row.auth_type = payload.auth_type or "unconfigured"
        row.voice_protocol = payload.voice_protocol or "unconfigured"
        row.updated_by_user_id = admin_user_id

        if payload.clear_api_credentials:
            row.api_credentials_encrypted = None
            row.api_credentials_hint = None
        elif payload.api_credentials and payload.api_credentials.strip():
            raw_cred = payload.api_credentials.strip()
            row.api_credentials_encrypted = encrypt_secret(raw_cred, secret_key)
            row.api_credentials_hint = mask_secret(raw_cred)

        if payload.clear_webhook_secret:
            row.webhook_secret_encrypted = None
            row.webhook_secret_hint = None
        elif payload.webhook_secret and payload.webhook_secret.strip():
            raw_sec = payload.webhook_secret.strip()
            row.webhook_secret_encrypted = encrypt_secret(raw_sec, secret_key)
            row.webhook_secret_hint = mask_secret(raw_sec)

        health = self.adapter.test_connection(
            enabled=row.enabled,
            api_base_url=row.api_base_url,
            auth_type=row.auth_type,
            has_credentials=bool(row.api_credentials_encrypted),
            has_webhook_secret=bool(row.webhook_secret_encrypted),
        )
        row.connection_status = health.status
        row.last_error = None if health.ok else health.message

        self.db.commit()
        self.db.refresh(row)
        logger.info(
            "AI Receptionist config updated by admin_id=%s status=%s enabled=%s",
            admin_user_id,
            row.connection_status,
            row.enabled,
        )
        return self.serialize_masked_config(row)

    def run_connection_test(self) -> dict:
        row = self.get_or_create_config("callzen")
        health = self.adapter.test_connection(
            enabled=bool(row.enabled),
            api_base_url=row.api_base_url,
            auth_type=row.auth_type,
            has_credentials=bool(row.api_credentials_encrypted),
            has_webhook_secret=bool(row.webhook_secret_encrypted),
        )
        row.connection_status = health.status
        if health.ok:
            row.last_successful_connection_at = datetime.now(timezone.utc)
            row.last_error = None
        else:
            row.last_error = health.message
        self.db.commit()
        self.db.refresh(row)

        logger.info("AI Receptionist connection test status=%s", health.status)
        return {
            "ok": health.ok,
            "status": health.status,
            "message": health.message,
            "missing_materials": health.missing_materials,
            "checked_at": datetime.now(timezone.utc),
        }

    def create_session(self, *, channel: str, customer_user_id: int | None, metadata: dict) -> dict:
        row = self.get_or_create_config("callzen")
        token = f"rv_ai_{secrets.token_urlsafe(18)}"
        safe_meta = {
            k: v
            for k, v in (metadata or {}).items()
            if k in ALLOWED_SESSION_META_KEYS
        }
        safe_meta["turn_count"] = 0
        safe_meta["recent_turn_ids"] = []

        sess = AIReceptionistSession(
            session_token=token,
            provider_name=row.provider_name,
            channel=channel or "web",
            customer_user_id=customer_user_id,
            status="ACTIVE_LOCAL",
            metadata_json=safe_meta,
        )
        self.db.add(sess)
        self.db.commit()
        self.db.refresh(sess)
        return {
            "session_token": sess.session_token,
            "provider": sess.provider_name,
            "status": sess.status,
            "provider_ready": False,
        }

    def _get_validated_session(
        self,
        session_token: str,
        *,
        caller_user_id: int | None = None,
        allow_closed: bool = False,
    ) -> AIReceptionistSession:
        sess = self.db.scalar(
            select(AIReceptionistSession).where(AIReceptionistSession.session_token == session_token)
        )
        if not sess:
            raise NotFoundError("AI Receptionist session not found")

        if sess.customer_user_id is not None:
            if caller_user_id is None:
                raise UnauthorizedError("Authentication required for this receptionist session")
            if int(caller_user_id) != int(sess.customer_user_id):
                raise ForbiddenError("You do not have access to this receptionist session")

        if not allow_closed and sess.status == "CLOSED":
            raise ConflictError("This conversation session has already ended")

        started = sess.started_at
        if started is not None:
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - started > timedelta(hours=SESSION_TTL_HOURS):
                sess.status = "EXPIRED"
                sess.ended_at = sess.ended_at or datetime.now(timezone.utc)
                self.db.commit()
                raise ConflictError("Conversation session expired; please start a new session")

        return sess

    def dispatch_session_turn(
        self,
        *,
        session_token: str,
        caller_user_id: int | None,
        user_message: str,
        channel: str = "web",
        turn_id: str | None = None,
        context_summary: dict | None = None,
    ) -> dict:
        sess = self._get_validated_session(session_token, caller_user_id=caller_user_id)
        row = self.get_or_create_config(sess.provider_name)
        meta = dict(sess.metadata_json or {})
        recent_ids = list(meta.get("recent_turn_ids") or [])

        if turn_id and turn_id in recent_ids:
            return {
                "ok": True,
                "duplicate": True,
                "routed_to_provider": False,
                "fallback_to_local": True,
                "provider_status": row.connection_status or "NOT_CONFIGURED",
                "provider_message": "Duplicate turn request safely ignored.",
                "session_token": sess.session_token,
                "session_status": sess.status,
                "external_session_id": sess.external_session_id,
                "provider_reply": None,
            }

        # Sanitized context summary update only (never store secrets or raw audio)
        safe_ctx = {
            k: v
            for k, v in (context_summary or {}).items()
            if k in ALLOWED_SESSION_META_KEYS
        }
        meta.update(safe_ctx)
        meta["last_channel"] = channel or sess.channel
        meta["turn_count"] = int(meta.get("turn_count") or 0) + 1
        if turn_id:
            recent_ids.append(str(turn_id)[:80])
            meta["recent_turn_ids"] = recent_ids[-25:]

        sess.metadata_json = meta

        health = self.adapter.test_connection(
            enabled=bool(row.enabled),
            api_base_url=row.api_base_url,
            auth_type=row.auth_type,
            has_credentials=bool(row.api_credentials_encrypted),
            has_webhook_secret=bool(row.webhook_secret_encrypted),
        )

        # CallzenPlaceholderAdapter will raise ProviderNotConfiguredError cleanly if invoked;
        # until official docs exist, report honest status & activate local Roamy Vibes fallback.
        if not health.ok:
            self.db.commit()
            self.db.refresh(sess)
            return {
                "ok": True,
                "duplicate": False,
                "routed_to_provider": False,
                "fallback_to_local": True,
                "provider_status": health.status,
                "provider_message": health.message,
                "session_token": sess.session_token,
                "session_status": sess.status,
                "external_session_id": sess.external_session_id,
                "provider_reply": None,
            }

        try:
            provider_out = self.adapter.send_conversation_turn(
                config_summary=self.serialize_masked_config(row),
                session_token=sess.session_token,
                external_session_id=sess.external_session_id,
                user_message=user_message,
                context_summary=safe_ctx,
                turn_id=turn_id,
            )
            self.db.commit()
            return {
                "ok": True,
                "duplicate": False,
                "routed_to_provider": True,
                "fallback_to_local": False,
                "provider_status": "CONNECTED",
                "provider_message": None,
                "session_token": sess.session_token,
                "session_status": sess.status,
                "external_session_id": sess.external_session_id,
                "provider_reply": provider_out,
            }
        except ProviderNotConfiguredError as exc:
            self.db.commit()
            return {
                "ok": True,
                "duplicate": False,
                "routed_to_provider": False,
                "fallback_to_local": True,
                "provider_status": row.connection_status or "AWAITING_PROVIDER_DOCS",
                "provider_message": str(exc),
                "session_token": sess.session_token,
                "session_status": sess.status,
                "external_session_id": sess.external_session_id,
                "provider_reply": None,
            }

    def end_session(self, *, session_token: str, caller_user_id: int | None) -> dict:
        sess = self._get_validated_session(
            session_token, caller_user_id=caller_user_id, allow_closed=True
        )
        row = self.get_or_create_config(sess.provider_name)
        if sess.status != "CLOSED":
            sess.status = "CLOSED"
            sess.ended_at = datetime.now(timezone.utc)
            self.adapter.end_session(
                config_summary=self.serialize_masked_config(row),
                session_token=sess.session_token,
                external_session_id=sess.external_session_id,
            )
            self.db.commit()
            self.db.refresh(sess)
        return {
            "session_token": sess.session_token,
            "status": sess.status,
            "ended_at": sess.ended_at,
        }

    def process_webhook_event(
        self,
        *,
        provider_name: str,
        raw_body: bytes,
        headers: dict[str, str],
        parsed_body: dict,
    ) -> tuple[int, dict]:
        row = self.get_or_create_config(provider_name)
        webhook_secret = decrypt_secret(
            row.webhook_secret_encrypted,
            self.settings.secret_key,
            fallback_keys=self.settings.previous_secret_key_list,
        )
        event_type = str(
            parsed_body.get("event_type") or parsed_body.get("type") or parsed_body.get("event") or "UNSPECIFIED"
        )[:100]
        ext_id = parsed_body.get("event_id") or parsed_body.get("id")
        ext_id_str = str(ext_id)[:120] if ext_id is not None else None

        if ext_id_str:
            existing = self.db.scalar(
                select(AIReceptionistWebhookEvent).where(
                    AIReceptionistWebhookEvent.provider_name == provider_name,
                    AIReceptionistWebhookEvent.external_event_id == ext_id_str,
                )
            )
            if existing:
                logger.info("Duplicate webhook ignored provider=%s event_id=%s", provider_name, ext_id_str)
                return 200, {
                    "accepted": False,
                    "duplicate": True,
                    "status": "DUPLICATE_IGNORED",
                    "detail": "Duplicate webhook event ID safely ignored.",
                }

        if not row.enabled:
            proc_status = "REJECTED_DISABLED"
            status_code = 503
            err_msg = "Provider integration is disabled."
            verified = False
        else:
            verified, err_msg = self.adapter.verify_webhook_signature(
                raw_body=raw_body,
                headers=headers,
                webhook_secret=webhook_secret,
            )
            status_code = 401 if webhook_secret else 503
            proc_status = "REJECTED_UNVERIFIED" if webhook_secret else "REJECTED_UNCONFIGURED"

        ev = AIReceptionistWebhookEvent(
            provider_name=provider_name,
            external_event_id=ext_id_str,
            event_type=event_type,
            signature_verified=bool(verified),
            processing_status=proc_status,
            error_message=err_msg,
            payload_summary={"keys": sorted(list(parsed_body.keys()))[:20]},
        )
        self.db.add(ev)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            logger.info("Race-caught duplicate webhook provider=%s event_id=%s", provider_name, ext_id_str)
            return 200, {
                "accepted": False,
                "duplicate": True,
                "status": "DUPLICATE_IGNORED",
                "detail": "Duplicate webhook event ID safely ignored.",
            }

        logger.warning("Rejected %s webhook event=%s reason=%s", provider_name, event_type, proc_status)
        return status_code, {"accepted": False, "status": proc_status, "detail": err_msg}

    def list_recent_events(self, limit: int = 25) -> list[dict]:
        rows = self.db.scalars(
            select(AIReceptionistWebhookEvent)
            .order_by(AIReceptionistWebhookEvent.received_at.desc(), AIReceptionistWebhookEvent.id.desc())
            .limit(max(1, min(limit, 100)))
        ).all()
        return [
            {
                "id": r.id,
                "provider_name": r.provider_name,
                "external_event_id": r.external_event_id,
                "event_type": r.event_type,
                "signature_verified": bool(r.signature_verified),
                "processing_status": r.processing_status,
                "error_message": r.error_message,
                "payload_summary": r.payload_summary or {},
                "received_at": r.received_at,
            }
            for r in rows
        ]
