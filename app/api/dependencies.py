from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.exceptions.errors import ForbiddenError, UnauthorizedError
from app.models import User
from app.repositories.user_repository import UserRepository
from app.utils.permissions import has_permission
from app.utils.security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not creds:
        raise UnauthorizedError()
    payload = decode_token(creds.credentials)
    user = UserRepository(db).get(int(payload["sub"]))
    if not user or not user.is_active:
        raise UnauthorizedError("Account not found or disabled")
    return user


def get_optional_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User | None:
    if not creds:
        return None
    try:
        return get_current_user(creds, db)
    except UnauthorizedError:
        return None


def require_permission(*permissions: str):
    """Allow the request if the user has ANY of the listed permissions."""
    def checker(user: User = Depends(get_current_user)) -> User:
        if not any(has_permission(user.role, p) for p in permissions):
            raise ForbiddenError()
        return user
    return checker
