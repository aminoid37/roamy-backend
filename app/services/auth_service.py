from sqlalchemy.orm import Session

from app.exceptions.errors import ConflictError, UnauthorizedError
from app.models import User
from app.models.enums import Role
from app.repositories.user_repository import UserRepository
from app.schemas.user import RegisterIn
from app.utils.security import create_access_token, hash_password, verify_password


class AuthService:
    def __init__(self, db: Session):
        self.users = UserRepository(db)

    def register(self, data: RegisterIn, role: str = Role.CUSTOMER) -> User:
        email = data.email.lower()
        if self.users.get_by_email(email):
            raise ConflictError("Email already registered")
        user = User(name=data.name, email=email, mobile=data.mobile,
                    password_hash=hash_password(data.password), role=role)
        return self.users.add(user)

    def login(self, email: str, password: str) -> tuple[str, User]:
        user = self.users.get_by_email(email)
        if not user or not user.is_active or not verify_password(password, user.password_hash):
            raise UnauthorizedError("Invalid email or password")
        return create_access_token(user.id, user.role), user

    def bootstrap_superadmin(self, email: str, password: str) -> None:
        """Create the first Super Admin from env variables (no seed file needed)."""
        if not email or not password or self.users.get_by_email(email):
            return
        self.users.add(User(name="Super Admin", email=email.lower(),
                            password_hash=hash_password(password), role=Role.SUPER_ADMIN))
