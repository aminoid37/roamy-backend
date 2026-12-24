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

    def bootstrap_superadmin(
        self,
        email: str,
        password: str,
        *,
        require_in_production: bool = False,
    ) -> None:
        """Create the first Super Admin from env variables (no seed file needed)."""
        clean_email = (email or "").strip().lower()
        clean_password = (password or "").strip()

        if require_in_production and clean_password == "ChangeMe@12345":
            raise RuntimeError(
                "SUPERADMIN_PASSWORD must not use the default 'ChangeMe@12345' password in production."
            )

        if not clean_email or not clean_password:
            if require_in_production:
                if clean_email or clean_password or not self.users.active_by_role(Role.SUPER_ADMIN):
                    raise RuntimeError(
                        "SUPERADMIN_EMAIL and SUPERADMIN_PASSWORD must be configured in production "
                        "to bootstrap a Super Admin account."
                    )
            return

        if self.users.get_by_email(clean_email):
            return

        self.users.add(
            User(
                name="Super Admin",
                email=clean_email,
                password_hash=hash_password(clean_password),
                role=Role.SUPER_ADMIN,
            )
        )
