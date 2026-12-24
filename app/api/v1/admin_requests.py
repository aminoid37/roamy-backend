"""
API Endpoints for Admin Group Tour Requests & Enquiries (Phase GA6).
Permissions:
- SALES_EXECUTIVE, ADMIN, SUPER_ADMIN can view and manage requests.
- SALES_EXECUTIVE is scoped to assigned requests only.
"""
from datetime import date
from typing import Any
from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, require_permission
from app.models.user import User
from app.services.group_requests_service import GroupRequestsService

router = APIRouter(prefix="/admin/group-requests", tags=["Admin Group Requests"])


class UpdateRequestIn(BaseModel):
    tab: str = "private"
    status: str | None = None
    assigned_to: int | None = None
    notes: str | None = None


class AddActivityIn(BaseModel):
    tab: str = "private"
    kind: str = "NOTE"  # NOTE | CALL | WHATSAPP | STATUS | QUOTE
    text: str


class BulkAssignIn(BaseModel):
    tab: str = "private"
    request_ids: list[int]
    user_id: int


class NotifyDepartureIn(BaseModel):
    departure_id: int


@router.get("")
def list_group_requests(
    tab: str = Query("private", description="Tab: private | notify | waitlist | enquiries"),
    status: str | None = Query(None),
    assigned_to: str | None = Query(None),
    destination: str | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    q: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.view_own", "lead.view_all", "inventory.manage")),
):
    svc = GroupRequestsService(db)
    return svc.list_requests(
        user=user,
        tab=tab,
        status=status,
        assigned_to=assigned_to,
        destination=destination,
        date_from=date_from,
        date_to=date_to,
        q=q,
        page=page,
        page_size=page_size,
    )


@router.get("/export")
def export_group_requests_csv(
    tab: str = Query("private"),
    status: str | None = Query(None),
    assigned_to: str | None = Query(None),
    destination: str | None = Query(None),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    q: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.view_own", "lead.view_all", "inventory.manage")),
):
    svc = GroupRequestsService(db)
    csv_content = svc.export_csv(
        user=user,
        tab=tab,
        status=status,
        assigned_to=assigned_to,
        destination=destination,
        date_from=date_from,
        date_to=date_to,
        q=q,
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=group_requests_{tab}.csv"},
    )


@router.get("/{request_id}")
def get_request_detail(
    request_id: int,
    tab: str = Query("private"),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.view_own", "lead.view_all", "inventory.manage")),
):
    svc = GroupRequestsService(db)
    return svc.get_request_detail(request_id=request_id, tab=tab, user=user)


@router.patch("/{request_id}")
def update_group_request(
    request_id: int,
    data: UpdateRequestIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.manage", "inventory.manage", "lead.view_own")),
):
    svc = GroupRequestsService(db)
    res = {}
    if data.status:
        res = svc.change_status(request_id=request_id, tab=data.tab, new_status=data.status, current_user=user)
    if data.assigned_to is not None or "assigned_to" in data.model_fields_set:
        res = svc.assign_request(request_id=request_id, tab=data.tab, user_id=data.assigned_to, current_user=user)
    if data.notes:
        svc.add_activity(request_id=request_id, tab=data.tab, kind="NOTE", text=data.notes, current_user=user)
    return res or {"success": True}


@router.post("/{request_id}/activity")
def add_request_activity(
    request_id: int,
    data: AddActivityIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.manage", "inventory.manage", "lead.view_own")),
):
    svc = GroupRequestsService(db)
    return svc.add_activity(
        request_id=request_id,
        tab=data.tab,
        kind=data.kind,
        text=data.text,
        current_user=user,
    )


@router.post("/{request_id}/convert-quote")
def convert_to_quote(
    request_id: int,
    tab: str = Query("private"),
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.manage", "inventory.manage", "lead.view_own")),
):
    svc = GroupRequestsService(db)
    return svc.convert_to_quote(request_id=request_id, tab=tab, current_user=user)


@router.post("/{request_id}/notify")
def notify_departure(
    request_id: int,
    data: NotifyDepartureIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.manage", "inventory.manage")),
):
    svc = GroupRequestsService(db)
    return svc.notify_departure(notify_request_id=request_id, departure_id=data.departure_id, current_user=user)


@router.post("/bulk-assign")
def bulk_assign_requests(
    data: BulkAssignIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("lead.manage", "inventory.manage")),
):
    svc = GroupRequestsService(db)
    return svc.bulk_assign(
        request_ids=data.request_ids,
        tab=data.tab,
        user_id=data.user_id,
        current_user=user,
    )
