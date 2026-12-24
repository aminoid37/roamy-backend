from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.database.session import get_db
from app.models import User
from app.services import admin_notifications_service

router = APIRouter(prefix="/admin/notifications", tags=["Admin Notifications"])


@router.get("")
def get_admin_notifications(
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("report.view", "lead.view_all", "lead.view_own")),
):
    return admin_notifications_service.list_notifications(db, user)


@router.post("/mark-all-read")
def mark_all_admin_notifications_read(
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("report.view", "lead.view_all", "lead.view_own")),
):
    return admin_notifications_service.mark_all_notifications_read(db, user)


@router.post("/{notification_key:path}/read")
def mark_single_admin_notification_read(
    notification_key: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("report.view", "lead.view_all", "lead.view_own")),
):
    return admin_notifications_service.mark_notification_read(db, user, notification_key)
