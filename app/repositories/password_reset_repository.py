from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.password_reset import PasswordResetOTP


class PasswordResetRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, record: PasswordResetOTP) -> PasswordResetOTP:
        self.db.add(record)
        self.db.flush()
        return record

    def invalidate_open_otps(self, user_id: int) -> None:
        self.db.execute(
            update(PasswordResetOTP)
            .where(
                PasswordResetOTP.user_id == user_id,
                PasswordResetOTP.is_used.is_(False),
                PasswordResetOTP.is_invalidated.is_(False),
            )
            .values(is_invalidated=True)
        )

    def get_latest_pending_otp(self, user_id: int) -> PasswordResetOTP | None:
        return self.db.scalar(
            select(PasswordResetOTP)
            .where(
                PasswordResetOTP.user_id == user_id,
                PasswordResetOTP.is_verified.is_(False),
                PasswordResetOTP.is_used.is_(False),
                PasswordResetOTP.is_invalidated.is_(False),
            )
            .order_by(PasswordResetOTP.id.desc())
        )

    def get_valid_verified_reset(self, user_id: int, reset_token_hash: str) -> PasswordResetOTP | None:
        return self.db.scalar(
            select(PasswordResetOTP)
            .where(
                PasswordResetOTP.user_id == user_id,
                PasswordResetOTP.reset_token_hash == reset_token_hash,
                PasswordResetOTP.is_verified.is_(True),
                PasswordResetOTP.is_used.is_(False),
                PasswordResetOTP.is_invalidated.is_(False),
            )
            .order_by(PasswordResetOTP.id.desc())
        )
