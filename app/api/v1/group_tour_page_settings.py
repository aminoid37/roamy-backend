"""
API Endpoints for Group Tour Page Settings (Phase GA6).
Permissions:
- setting.manage or SUPER_ADMIN / ADMIN to edit and publish page settings.
"""
from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_permission
from app.models.user import User
from app.services.group_tour_page_settings_service import GroupTourPageSettingsService

router = APIRouter(prefix="/admin/page-settings", tags=["Admin Page Settings"])


class DraftSaveIn(BaseModel):
    content: dict = Field(default_factory=dict)
    filters: dict = Field(default_factory=dict)
    display: dict = Field(default_factory=dict)
    seo: dict = Field(default_factory=dict)
    summary: str | None = None


class PublishIn(BaseModel):
    summary: str | None = None


class RestoreIn(BaseModel):
    publish_immediately: bool = False


@router.get("")
def get_page_settings(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    svc = GroupTourPageSettingsService(db)
    return svc.get_admin_settings_view()


@router.put("/draft")
def save_draft(
    data: DraftSaveIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    svc = GroupTourPageSettingsService(db)
    return svc.save_draft(
        content=data.content,
        filters=data.filters,
        display=data.display,
        seo=data.seo,
        user_id=user.id,
        summary=data.summary,
    )


@router.post("/publish")
def publish_draft(
    data: PublishIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    summary = data.summary if data else None
    svc = GroupTourPageSettingsService(db)
    return svc.publish_draft(user_id=user.id, summary=summary)


@router.post("/discard")
def discard_draft(
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    svc = GroupTourPageSettingsService(db)
    return svc.discard_draft(user_id=user.id)


@router.get("/history")
def get_history(
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    svc = GroupTourPageSettingsService(db)
    return svc.get_history()


@router.post("/history/{history_id}/restore")
def restore_version(
    history_id: int,
    data: RestoreIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("setting.manage", "inventory.manage")),
):
    publish_imm = data.publish_immediately if data else False
    svc = GroupTourPageSettingsService(db)
    return svc.restore_version(history_id=history_id, user_id=user.id, publish_immediately=publish_imm)
