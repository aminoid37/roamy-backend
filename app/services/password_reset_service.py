from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.exceptions.errors import BadRequestError
from app.models.base import utcnow
from app.models.enums import Role
from app.models.password_reset import PasswordResetOTP
from app.repositories.password_reset_repository import PasswordResetRepository
from app.repositories.user_repository import UserRepository
from app.services.email_service import EmailService
from app.utils.rate_limit import otp_rate_limiter
from app.utils.security import hash_password


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _hash_otp(user_id: int, otp: str) -> str:
    secret = get_settings().secret_key.encode("utf-8")
    payload = f"otp:{user_id}:{otp}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def _hash_reset_token(token: str) -> str:
    secret = get_settings().secret_key.encode("utf-8")
    payload = f"reset:{token}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


class PasswordResetService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)
        self.resets = PasswordResetRepository(db)

    def _dispatch_otp(self, email: str, client_ip: str, is_resend: bool) -> dict:
        s = get_settings()
        EmailService.ensure_configured()

        otp_rate_limiter.check(
            f"otp_req:ip:{client_ip}",
            max_requests=max(s.otp_rate_limit_max_requests * 3, 15),
            window_seconds=s.otp_rate_limit_window_seconds,
            message="Too many password reset requests from this network. Please wait before trying again.",
        )
        otp_rate_limiter.check(
            f"otp_req:email:{email}",
            max_requests=s.otp_rate_limit_max_requests,
            window_seconds=s.otp_rate_limit_window_seconds,
            message="Too many password reset requests for this email. Please wait before trying again.",
        )

        cooldown_key = f"otp_cooldown:{email}"
        if is_resend:
            otp_rate_limiter.check_and_mark_cooldown(
                cooldown_key,
                s.otp_resend_cooldown_seconds,
                "Please wait before requesting another verification code",
            )
        else:
            otp_rate_limiter.mark_cooldown(cooldown_key)

        user = self.users.get_by_email(email)
        if user and user.is_active and user.role == Role.CUSTOMER:
            self.resets.invalidate_open_otps(user.id)

            otp = f"{secrets.randbelow(1_000_000):06d}"
            now = utcnow()
            record = PasswordResetOTP(
                user_id=user.id,
                email=user.email,
                otp_hash=_hash_otp(user.id, otp),
                otp_expires_at=now + timedelta(minutes=s.otp_expire_minutes),
                attempts=0,
                is_verified=False,
                is_used=False,
                is_invalidated=False,
                created_at=now,
            )
            self.resets.add(record)
            self.db.commit()

            try:
                EmailService.send_password_reset_otp(
                    to_email=user.email,
                    customer_name=user.name,
                    otp=otp,
                    expire_minutes=s.otp_expire_minutes,
                )
            except Exception:
                # Roll back undelivered OTP record so user can retry cleanly once SMTP recovers.
                self.db.delete(record)
                self.db.commit()
                raise

        return {
            "message": "If an active customer account exists for that email, a 6-digit verification code has been sent.",
            "expires_in_seconds": s.otp_expire_minutes * 60,
            "resend_cooldown_seconds": s.otp_resend_cooldown_seconds,
        }

    def request_otp(self, email: str, client_ip: str) -> dict:
        return self._dispatch_otp(email=email, client_ip=client_ip, is_resend=False)

    def resend_otp(self, email: str, client_ip: str) -> dict:
        return self._dispatch_otp(email=email, client_ip=client_ip, is_resend=True)

    def verify_otp(self, email: str, otp: str, client_ip: str) -> dict:
        s = get_settings()
        otp_rate_limiter.check(
            f"otp_verify:{client_ip}:{email}",
            max_requests=s.otp_verify_rate_limit_max_attempts,
            window_seconds=s.otp_rate_limit_window_seconds,
            message="Too many verification attempts. Please request a new code later.",
        )

        user = self.users.get_by_email(email)
        if not user or not user.is_active or user.role != Role.CUSTOMER:
            raise BadRequestError("Invalid or expired verification code.")

        record = self.resets.get_latest_pending_otp(user.id)
        if not record:
            raise BadRequestError("Invalid or expired verification code.")

        now = utcnow()
        if now > _ensure_utc(record.otp_expires_at):
            record.is_invalidated = True
            self.db.commit()
            raise BadRequestError("Verification code has expired. Please request a new one.")

        if record.attempts >= s.otp_max_attempts:
            record.is_invalidated = True
            self.db.commit()
            raise BadRequestError("Maximum verification attempts exceeded. Please request a new verification code.")

        expected_hash = _hash_otp(user.id, otp)
        if not hmac.compare_digest(expected_hash, record.otp_hash):
            record.attempts += 1
            if record.attempts >= s.otp_max_attempts:
                record.is_invalidated = True
                self.db.commit()
                raise BadRequestError("Maximum verification attempts exceeded. Please request a new verification code.")
            remaining = s.otp_max_attempts - record.attempts
            self.db.commit()
            raise BadRequestError(
                f"Incorrect verification code. {remaining} attempt{'s' if remaining != 1 else ''} remaining."
            )

        reset_token = secrets.token_urlsafe(48)
        record.is_verified = True
        record.verified_at = now
        record.reset_token_hash = _hash_reset_token(reset_token)
        record.reset_token_expires_at = now + timedelta(minutes=s.reset_token_expire_minutes)
        self.db.commit()

        return {
            "message": "Email verified successfully.",
            "reset_token": reset_token,
            "expires_in_seconds": s.reset_token_expire_minutes * 60,
        }

    def reset_password(self, email: str, reset_token: str, new_password: str) -> dict:
        user = self.users.get_by_email(email)
        if not user or not user.is_active or user.role != Role.CUSTOMER:
            raise BadRequestError("Invalid or expired password reset session. Please verify your email again.")

        token_hash = _hash_reset_token(reset_token)
        record = self.resets.get_valid_verified_reset(user.id, token_hash)
        if not record or not record.reset_token_expires_at:
            raise BadRequestError("Invalid or expired password reset session. Please verify your email again.")

        now = utcnow()
        if now > _ensure_utc(record.reset_token_expires_at):
            record.is_invalidated = True
            self.db.commit()
            raise BadRequestError("Password reset session has expired. Please start again.")

        user.password_hash = hash_password(new_password)
        record.is_used = True
        record.used_at = now
        self.resets.invalidate_open_otps(user.id)
        self.db.commit()

        return {
            "message": "Your password has been updated successfully. You can now log in using your new password."
        }
