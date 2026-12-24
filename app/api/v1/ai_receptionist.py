import json
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_optional_user, require_permission
from app.database.session import get_db
from app.models import User
from app.schemas.ai_receptionist import (
    ConnectionTestOut,
    IntegrationConfigMaskedOut,
    IntegrationConfigUpdateIn,
    PublicIntegrationStatusOut,
    SessionCreateIn,
    SessionCreateOut,
    SessionEndOut,
    SessionTurnIn,
    SessionTurnOut,
    WebhookEventOut,
)
from app.services.ai_receptionist.integration_service import AIReceptionistIntegrationService

router = APIRouter(prefix="/ai-receptionist", tags=["AI Receptionist Integration"])


@router.get("/status", response_model=PublicIntegrationStatusOut)
def get_public_integration_status(db: Session = Depends(get_db)):
    """Public non-sensitive status indicator for the frontend AI Concierge."""
    return AIReceptionistIntegrationService(db).get_public_status()


@router.post("/sessions", response_model=SessionCreateOut, status_code=201)
def create_receptionist_session(
    data: SessionCreateIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """Initialize backend session tracking for future provider synchronization."""
    return AIReceptionistIntegrationService(db).create_session(
        channel=data.channel,
        customer_user_id=user.id if user else None,
        metadata=data.metadata,
    )


@router.post("/sessions/{session_token}/turns", response_model=SessionTurnOut)
def dispatch_session_turn(
    session_token: str,
    data: SessionTurnIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """Validate session, check provider readiness, and route or fall back to local travel engine."""
    return AIReceptionistIntegrationService(db).dispatch_session_turn(
        session_token=session_token,
        caller_user_id=user.id if user else None,
        user_message=data.user_message,
        channel=data.channel,
        turn_id=data.turn_id,
        context_summary=data.context_summary,
    )


@router.post("/sessions/{session_token}/end", response_model=SessionEndOut)
def end_receptionist_session(
    session_token: str,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """Close internal receptionist session and invoke provider termination hook if configured."""
    return AIReceptionistIntegrationService(db).end_session(
        session_token=session_token,
        caller_user_id=user.id if user else None,
    )


@router.post("/webhook/callzen")
async def receive_callzen_webhook(request: Request, response: Response, db: Session = Depends(get_db)):
    """
    Prepared Callzen webhook receiver.
    Rejects unconfigured/unverified deliveries safely until official signature verification docs arrive.
    """
    raw_body = await request.body()
    try:
        parsed_body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        if not isinstance(parsed_body, dict):
            parsed_body = {}
    except Exception:
        parsed_body = {}

    headers = {k.lower(): v for k, v in request.headers.items()}
    code, result = AIReceptionistIntegrationService(db).process_webhook_event(
        provider_name="callzen",
        raw_body=raw_body,
        headers=headers,
        parsed_body=parsed_body,
    )
    response.status_code = code
    return result


@router.get("/admin/config", response_model=IntegrationConfigMaskedOut)
def get_admin_integration_config(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage")),
):
    svc = AIReceptionistIntegrationService(db)
    row = svc.get_or_create_config("callzen")
    return svc.serialize_masked_config(row)


@router.put("/admin/config", response_model=IntegrationConfigMaskedOut)
def update_admin_integration_config(
    data: IntegrationConfigUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage")),
):
    return AIReceptionistIntegrationService(db).update_config(data, admin_user_id=user.id)


@router.post("/admin/test-connection", response_model=ConnectionTestOut)
def test_admin_integration_connection(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage")),
):
    return AIReceptionistIntegrationService(db).run_connection_test()


@router.get("/admin/events", response_model=list[WebhookEventOut])
def list_admin_webhook_events(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage")),
):
    return AIReceptionistIntegrationService(db).list_recent_events(limit=25)
