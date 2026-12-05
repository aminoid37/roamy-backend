from sqlalchemy import select
from app.models import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email.lower()))

    def list_all(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.id)))

    def active_by_role(self, role: str) -> list[User]:
        return list(self.db.scalars(select(User).where(User.role == role, User.is_active.is_(True))))
