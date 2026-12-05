from sqlalchemy import func, select
from app.models import Lead, LeadActivity
from app.repositories.base import BaseRepository


class LeadRepository(BaseRepository[Lead]):
    model = Lead

    def search(self, *, assigned_to=None, status=None, q=None) -> list[Lead]:
        stmt = select(Lead).order_by(Lead.id.desc())
        if assigned_to is not None:
            stmt = stmt.where(Lead.assigned_to == assigned_to)
        if status:
            stmt = stmt.where(Lead.status == status)
        if q:
            like = f"%{q}%"
            stmt = stmt.where(Lead.name.ilike(like) | Lead.mobile.ilike(like))
        return list(self.db.scalars(stmt))

    def find_recent_by_mobile(self, mobile: str) -> Lead | None:
        return self.db.scalar(select(Lead).where(Lead.mobile == mobile).order_by(Lead.id.desc()))

    def open_count_for(self, user_id: int) -> int:
        return self.db.scalar(select(func.count()).select_from(Lead).where(
            Lead.assigned_to == user_id, Lead.status.notin_(["BOOKED", "LOST"]))) or 0

    def count_by_status(self, assigned_to=None) -> dict[str, int]:
        stmt = select(Lead.status, func.count()).group_by(Lead.status)
        if assigned_to is not None:
            stmt = stmt.where(Lead.assigned_to == assigned_to)
        return {s: n for s, n in self.db.execute(stmt).all()}

    def add_activity(self, lead_id: int, kind: str, text: str, user_id: int | None = None) -> LeadActivity:
        act = LeadActivity(lead_id=lead_id, kind=kind, text=text, created_by=user_id)
        self.db.add(act)
        self.db.commit()
        self.db.refresh(act)
        return act

    def activities(self, lead_id: int) -> list[LeadActivity]:
        return list(self.db.scalars(select(LeadActivity).where(LeadActivity.lead_id == lead_id).order_by(LeadActivity.id.desc())))
