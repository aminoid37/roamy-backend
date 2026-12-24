import re
from pydantic import BaseModel, Field, field_validator, model_validator

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_OTP_RE = re.compile(r"^\d{6}$")
_SPECIAL_RE = re.compile(r"[^A-Za-z0-9]")


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 255:
        raise ValueError("Please enter a valid email address")
    return cleaned


def validate_strong_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters")
    if not any(c.isupper() for c in password):
        raise ValueError("Password must contain at least 1 uppercase letter")
    if not any(c.islower() for c in password):
        raise ValueError("Password must contain at least 1 lowercase letter")
    if not any(c.isdigit() for c in password):
        raise ValueError("Password must contain at least 1 number")
    if not _SPECIAL_RE.search(password):
        raise ValueError("Password must contain at least 1 special character")
    return password


class ForgotPasswordIn(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)


class ForgotPasswordOut(BaseModel):
    message: str
    expires_in_seconds: int
    resend_cooldown_seconds: int


class VerifyOtpIn(BaseModel):
    email: str
    otp: str = Field(..., min_length=6, max_length=6)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("otp")
    @classmethod
    def check_otp(cls, v: str) -> str:
        cleaned = v.strip()
        if not _OTP_RE.match(cleaned):
            raise ValueError("Verification code must be exactly 6 digits")
        return cleaned


class VerifyOtpOut(BaseModel):
    message: str
    reset_token: str
    expires_in_seconds: int


class ResetPasswordIn(BaseModel):
    email: str
    reset_token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
    confirm_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _normalize_email(v)

    @field_validator("new_password")
    @classmethod
    def check_strength(cls, v: str) -> str:
        return validate_strong_password(v)

    @model_validator(mode="after")
    def check_match(self) -> "ResetPasswordIn":
        if self.new_password != self.confirm_password:
            raise ValueError("New password and confirmation do not match")
        return self


class MessageOut(BaseModel):
    message: str
