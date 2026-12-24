from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.auth_reset import (
    ForgotPasswordIn,
    ForgotPasswordOut,
    MessageOut,
    ResetPasswordIn,
    VerifyOtpIn,
    VerifyOtpOut,
)
from app.services.password_reset_service import PasswordResetService

router = APIRouter(prefix="/auth", tags=["Auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/forgot-password", response_model=ForgotPasswordOut)
def forgot_password(payload: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)):
    return PasswordResetService(db).request_otp(email=payload.email, client_ip=_client_ip(request))


@router.post("/resend-otp", response_model=ForgotPasswordOut)
def resend_otp(payload: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)):
    return PasswordResetService(db).resend_otp(email=payload.email, client_ip=_client_ip(request))


@router.post("/verify-otp", response_model=VerifyOtpOut)
def verify_otp(payload: VerifyOtpIn, request: Request, db: Session = Depends(get_db)):
    return PasswordResetService(db).verify_otp(email=payload.email, otp=payload.otp, client_ip=_client_ip(request))


@router.post("/reset-password", response_model=MessageOut)
def reset_password(payload: ResetPasswordIn, db: Session = Depends(get_db)):
    return PasswordResetService(db).reset_password(
        email=payload.email,
        reset_token=payload.reset_token,
        new_password=payload.new_password,
    )
