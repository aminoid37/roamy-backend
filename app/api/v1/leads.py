from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.exceptions.errors import ForbiddenError
from app.models import User
from app.schemas.lead import ActivityOut, LeadIn, LeadOut, LeadUpdateIn, NoteIn
from app.services.lead_service import LeadService
from app.utils.permissions import has_permission

router = APIRouter(prefix="/leads", tags=["Leads"])


@router.post("", response_model=LeadOut, status_code=201, summary="Public enquiry (no login needed)")
def create_lead(data: LeadIn, db: Session = Depends(get_db)):
    return LeadService(db).capture(data)


def _staff(user: User = Depends(get_current_user)) -> User:
    if not (has_permission(user.role, "lead.view_own") or has_permission(user.role, "lead.view_all")):
        raise ForbiddenError()
    return user


@router.get("", response_model=list[LeadOut])
def list_leads(status: str | None = None, q: str | None = None, db: Session = Depends(get_db), user: User = Depends(_staff)):
    return LeadService(db).list_for(user, status, q)


@router.get("/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: int, db: Session = Depends(get_db), user: User = Depends(_staff)):
    return LeadService(db).get_for(user, lead_id)


@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, data: LeadUpdateIn, db: Session = Depends(get_db), user: User = Depends(_staff)):
    return LeadService(db).update(user, lead_id, data)


@router.get("/{lead_id}/activities", response_model=list[ActivityOut])
def activities(lead_id: int, db: Session = Depends(get_db), user: User = Depends(_staff)):
    svc = LeadService(db)
    svc.get_for(user, lead_id)
    return svc.repo.activities(lead_id)


@router.post("/{lead_id}/notes", response_model=ActivityOut, status_code=201)
def add_note(lead_id: int, data: NoteIn, db: Session = Depends(get_db), user: User = Depends(_staff)):
    return LeadService(db).add_note(user, lead_id, data.text)
