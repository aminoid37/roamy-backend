from sqlalchemy.orm import Session

from app.exceptions.errors import ForbiddenError, NotFoundError
from app.models import Lead, User
from app.models.enums import LeadStatus, Role
from app.repositories.lead_repository import LeadRepository
from app.repositories.user_repository import UserRepository
from app.schemas.lead import LeadIn, LeadUpdateIn
from app.utils.permissions import has_permission


def score_lead(data: LeadIn) -> str:
    pts = 0
    if data.source in {"CALLBACK", "WHATSAPP", "VOICE", "AI_CHAT"}:
        pts += 2
    if data.travel_date:
        pts += 1
    if (data.people_count or 0) >= 4:
        pts += 1
    if data.budget:
        pts += 1
    return "HOT" if pts >= 4 else "WARM" if pts >= 2 else "COLD"


class LeadService:
    def __init__(self, db: Session):
        self.repo = LeadRepository(db)
        self.users = UserRepository(db)

    def _pick_executive(self) -> int | None:
        """Assign to the active Sales Executive with the fewest open leads."""
        execs = self.users.active_by_role(Role.SALES_EXECUTIVE)
        if not execs:
            return None
        return min(execs, key=lambda u: self.repo.open_count_for(u.id)).id

    def capture(self, data: LeadIn) -> Lead:
        existing = self.repo.find_recent_by_mobile(data.mobile)
        if existing and existing.status not in (LeadStatus.BOOKED, LeadStatus.LOST):
            self.repo.add_activity(existing.id, "SYSTEM", f"Repeat enquiry from {data.source}")
            return existing
        lead = Lead(**data.model_dump(), score=score_lead(data), assigned_to=self._pick_executive())
        lead = self.repo.add(lead)
        self.repo.add_activity(lead.id, "SYSTEM", f"Lead created from {data.source}")
        return lead

    def list_for(self, user: User, status=None, q=None) -> list[Lead]:
        if has_permission(user.role, "lead.view_all"):
            return self.repo.search(status=status, q=q)
        if has_permission(user.role, "lead.view_own"):
            return self.repo.search(assigned_to=user.id, status=status, q=q)
        raise ForbiddenError()

    def get_for(self, user: User, lead_id: int) -> Lead:
        lead = self.repo.get(lead_id)
        if not lead:
            raise NotFoundError("Lead not found")
        if not has_permission(user.role, "lead.view_all") and lead.assigned_to != user.id:
            raise ForbiddenError("This lead is not assigned to you")
        return lead

    def update(self, user: User, lead_id: int, data: LeadUpdateIn) -> Lead:
        lead = self.get_for(user, lead_id)
        if data.status and data.status in LeadStatus.ALL and data.status != lead.status:
            self.repo.add_activity(lead.id, "STATUS", f"{lead.status} -> {data.status}", user.id)
            lead.status = data.status
        if data.assigned_to is not None:
            if not has_permission(user.role, "lead.assign"):
                raise ForbiddenError("You cannot assign leads")
            lead.assigned_to = data.assigned_to
            self.repo.add_activity(lead.id, "SYSTEM", f"Assigned to user {data.assigned_to}", user.id)
        return self.repo.save(lead)

    def add_note(self, user: User, lead_id: int, text: str):
        lead = self.get_for(user, lead_id)
        return self.repo.add_activity(lead.id, "NOTE", text, user.id)
