from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.database.session import get_db
from app.models import User
from app.services import dashboard_service

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/stats")
def stats(db: Session = Depends(get_db), user: User = Depends(require_permission("report.view", "lead.view_all", "lead.view_own"))):
    return dashboard_service.stats(db, user)
