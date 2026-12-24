from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.exceptions.errors import ConflictError, ForbiddenError, NotFoundError
from app.models import Booking, Lead, LeadActivity, User
from app.models.ai_receptionist import AIReceptionistIntegration, AIReceptionistSession
from app.models.enums import Role
from app.repositories.user_repository import UserRepository
from app.schemas.user import StaffCreateIn, UserUpdateIn
from app.services.auth_service import AuthService


class UserService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = UserRepository(db)

    def create_staff(self, actor: User, data: StaffCreateIn) -> User:
        if data.role not in Role.STAFF:
            raise ForbiddenError("Role must be a staff role")
        if data.role == Role.SUPER_ADMIN and actor.role != Role.SUPER_ADMIN:
            raise ForbiddenError("Only a Super Admin can create a Super Admin")
        return AuthService(self.db).register(data, role=data.role)

    def update(self, actor: User, user_id: int, data: UserUpdateIn) -> User:
        user = self.repo.get(user_id)
        if not user:
            raise NotFoundError("User not found")

        if user.role == Role.SUPER_ADMIN and actor.role != Role.SUPER_ADMIN:
            raise ForbiddenError("Only a Super Admin can modify a Super Admin account")

        if actor.id == user.id:
            if data.is_active is False:
                raise ForbiddenError("You cannot deactivate your own account")
            if data.role is not None and data.role != user.role:
                raise ForbiddenError("You cannot change your own role")

        if data.email is not None:
            normalized_email = data.email.strip().lower()
            if normalized_email != user.email:
                existing = self.repo.get_by_email(normalized_email)
                if existing and existing.id != user.id:
                    raise ConflictError("Email already registered")
                user.email = normalized_email

        if "mobile" in data.model_fields_set:
            user.mobile = data.mobile.strip() if data.mobile and data.mobile.strip() else None

        if data.role is not None:
            if data.role not in Role.ALL:
                raise ForbiddenError("Unknown role")
            if (data.role == Role.SUPER_ADMIN or user.role == Role.SUPER_ADMIN) and actor.role != Role.SUPER_ADMIN:
                raise ForbiddenError("Only a Super Admin can change Super Admin roles")
            user.role = data.role

        if data.is_active is not None:
            user.is_active = data.is_active
        if data.name is not None:
            cleaned_name = data.name.strip()
            if cleaned_name:
                user.name = cleaned_name
        return self.repo.save(user)

    def delete(self, actor: User, user_id: int) -> dict:
        user = self.repo.get(user_id)
        if not user:
            raise NotFoundError("User not found")
        if user.id == actor.id:
            raise ForbiddenError("You cannot delete your own account")
        if user.role == Role.SUPER_ADMIN:
            raise ForbiddenError("Super Admin accounts are protected and cannot be deleted")

        has_bookings = self.db.scalar(
            select(func.count()).select_from(Booking).where(Booking.customer_id == user_id)
        ) or 0
        if has_bookings > 0:
            raise ConflictError(
                "Cannot permanently delete a user with existing bookings. Deactivate the account instead."
            )

        has_leads = self.db.scalar(
            select(func.count()).select_from(Lead).where(Lead.assigned_to == user_id)
        ) or 0
        has_lead_activities = self.db.scalar(
            select(func.count())
            .select_from(LeadActivity)
            .where(LeadActivity.created_by == user_id)
        ) or 0
        if has_leads > 0 or has_lead_activities > 0:
            raise ConflictError(
                "Cannot permanently delete a user linked to lead records. Deactivate the account instead."
            )

        self.db.execute(
            update(AIReceptionistSession)
            .where(AIReceptionistSession.customer_user_id == user_id)
            .values(customer_user_id=None)
        )
        self.db.execute(
            update(AIReceptionistIntegration)
            .where(AIReceptionistIntegration.updated_by_user_id == user_id)
            .values(updated_by_user_id=None)
        )

        self.repo.delete(user)
        return {"deleted": True, "id": user_id}
