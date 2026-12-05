from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_permission
from app.database.session import get_db
from app.models import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import StaffCreateIn, UserOut, UserUpdateIn
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(require_permission("user.manage"))):
    return UserRepository(db).list_all()


@router.post("", response_model=UserOut, status_code=201)
def create_staff(data: StaffCreateIn, db: Session = Depends(get_db), actor: User = Depends(require_permission("user.manage"))):
    return UserService(db).create_staff(actor, data)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: int, data: UserUpdateIn, db: Session = Depends(get_db), actor: User = Depends(require_permission("user.manage"))):
    return UserService(db).update(actor, user_id, data)


@router.delete("/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), actor: User = Depends(require_permission("user.manage"))):
    return UserService(db).delete(actor, user_id)
