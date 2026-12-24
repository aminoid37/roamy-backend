from datetime import timedelta
import re

import pytest
from sqlalchemy import select

from app.config.settings import get_settings
from app.database.session import SessionLocal
from app.models.base import utcnow
from app.models.password_reset import PasswordResetOTP
from app.models.user import User
from app.services.email_service import EmailService
from app.utils.rate_limit import otp_rate_limiter


@pytest.fixture(autouse=True)
def reset_state(monkeypatch):
    otp_rate_limiter.reset()
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(s, "smtp_from_email", "no-reply@roamyvibes.com")
    monkeypatch.setattr(s, "otp_resend_cooldown_seconds", 0)
    monkeypatch.setattr(s, "otp_rate_limit_max_requests", 20)
    monkeypatch.setattr(s, "otp_verify_rate_limit_max_attempts", 20)
    yield
    otp_rate_limiter.reset()


def _register_customer(client, email: str, password: str = "OldPass@123") -> int:
    r = client.post(
        "/api/v1/auth/register",
        json={"name": "Priya Traveler", "email": email, "password": password},
    )
    assert r.status_code == 201, r.text
    return r.json()["user"]["id"]


def test_full_forgot_password_flow_end_to_end(client, monkeypatch):
    email = "flow.customer@roamyvibes.test"
    user_id = _register_customer(client, email, "Initial@123")

    captured = {}

    def fake_send(to_email: str, customer_name: str, otp: str, expire_minutes: int):
        captured["to"] = to_email
        captured["name"] = customer_name
        captured["otp"] = otp
        captured["expire_minutes"] = expire_minutes

    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(fake_send))

    # 1. Request OTP
    res = client.post("/api/v1/auth/forgot-password", json={"email": "  Flow.Customer@RoamyVibes.Test "})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["expires_in_seconds"] == 300
    assert "otp" not in body
    assert captured["to"] == email
    assert re.fullmatch(r"\d{6}", captured["otp"])

    # Verify DB stores hashed OTP, not plaintext
    with SessionLocal() as db:
        row = db.scalar(select(PasswordResetOTP).where(PasswordResetOTP.user_id == user_id).order_by(PasswordResetOTP.id.desc()))
        assert row is not None
        assert row.otp_hash != captured["otp"]
        assert len(row.otp_hash) == 64

    # 2. Verify OTP
    vres = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": captured["otp"]})
    assert vres.status_code == 200, vres.text
    reset_token = vres.json()["reset_token"]
    assert len(reset_token) >= 32

    # Reset token is hashed in DB
    with SessionLocal() as db:
        row = db.scalar(select(PasswordResetOTP).where(PasswordResetOTP.user_id == user_id).order_by(PasswordResetOTP.id.desc()))
        assert row.is_verified is True
        assert row.reset_token_hash is not None
        assert row.reset_token_hash != reset_token

    # Cannot reuse the same OTP after verification
    reuse_otp = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": captured["otp"]})
    assert reuse_otp.status_code == 400

    # 3. Reset Password
    rres = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": email,
            "reset_token": reset_token,
            "new_password": "NewStrong@456",
            "confirm_password": "NewStrong@456",
        },
    )
    assert rres.status_code == 200, rres.text

    # 4. Old password fails, new password succeeds
    old_login = client.post("/api/v1/auth/login", json={"email": email, "password": "Initial@123"})
    assert old_login.status_code == 401
    new_login = client.post("/api/v1/auth/login", json={"email": email, "password": "NewStrong@456"})
    assert new_login.status_code == 200

    # 5. Reusing reset token fails
    reuse_token = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": email,
            "reset_token": reset_token,
            "new_password": "Another@789",
            "confirm_password": "Another@789",
        },
    )
    assert reuse_token.status_code == 400


def test_invalid_email_and_non_existent_email_non_disclosure(client, monkeypatch):
    bad = client.post("/api/v1/auth/forgot-password", json={"email": "not-an-email"})
    assert bad.status_code == 422

    sent = []
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: sent.append(kw)))

    missing = client.post("/api/v1/auth/forgot-password", json={"email": "unknown.user@roamyvibes.test"})
    assert missing.status_code == 200
    assert sent == []

    # SuperAdmin staff email should not receive a customer OTP email
    staff = client.post("/api/v1/auth/forgot-password", json={"email": "admin@roamyvibes.test"})
    assert staff.status_code == 200
    assert sent == []


def test_wrong_otp_and_max_attempts_lockout(client, monkeypatch):
    email = "lockout@roamyvibes.test"
    _register_customer(client, email)

    captured = {}
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: captured.update(kw)))

    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    wrong_otp = "000000" if captured["otp"] != "000000" else "999999"

    for attempt in range(5):
        r = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": wrong_otp})
        assert r.status_code == 400
        if attempt == 4:
            assert "Maximum verification attempts exceeded" in r.json()["error"]["message"]

    # Even valid OTP fails once locked out
    r_valid = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": captured["otp"]})
    assert r_valid.status_code == 400


def test_expired_otp_rejected(client, monkeypatch):
    email = "expired.otp@roamyvibes.test"
    user_id = _register_customer(client, email)

    captured = {}
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: captured.update(kw)))
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200

    with SessionLocal() as db:
        row = db.scalar(select(PasswordResetOTP).where(PasswordResetOTP.user_id == user_id).order_by(PasswordResetOTP.id.desc()))
        row.otp_expires_at = utcnow() - timedelta(minutes=1)
        db.commit()

    r = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": captured["otp"]})
    assert r.status_code == 400
    assert "expired" in r.json()["error"]["message"].lower()


def test_resend_otp_invalidates_previous_and_enforces_cooldown(client, monkeypatch):
    email = "resend@roamyvibes.test"
    _register_customer(client, email)

    otps = []
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: otps.append(kw["otp"])))

    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    assert client.post("/api/v1/auth/resend-otp", json={"email": email}).status_code == 200
    assert len(otps) == 2

    # First OTP must now fail even if distinct
    if otps[0] != otps[1]:
        r_old = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": otps[0]})
        assert r_old.status_code == 400

    # Latest OTP succeeds
    r_new = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": otps[1]})
    assert r_new.status_code == 200

    # Cooldown blocks rapid resend
    monkeypatch.setattr(get_settings(), "otp_resend_cooldown_seconds", 60)
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    too_fast = client.post("/api/v1/auth/resend-otp", json={"email": email})
    assert too_fast.status_code == 429


def test_password_validation_and_expired_or_unverified_reset_token(client, monkeypatch):
    email = "pw.policy@roamyvibes.test"
    user_id = _register_customer(client, email)

    captured = {}
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: captured.update(kw)))
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    verify = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": captured["otp"]})
    assert verify.status_code == 200
    token = verify.json()["reset_token"]

    # Mismatch
    mismatch = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": email,
            "reset_token": token,
            "new_password": "Strong@123",
            "confirm_password": "Different@123",
        },
    )
    assert mismatch.status_code == 422

    # Weak passwords
    for weak in ["short@1", "nouppercase@123", "NOLOWERCASE@123", "NoDigits@abc", "NoSpecial123"]:
        w = client.post(
            "/api/v1/auth/reset-password",
            json={
                "email": email,
                "reset_token": token,
                "new_password": weak,
                "confirm_password": weak,
            },
        )
        assert w.status_code == 422

    # Bogus reset token without OTP verification
    bogus = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": email,
            "reset_token": "x" * 40,
            "new_password": "ValidStrong@123",
            "confirm_password": "ValidStrong@123",
        },
    )
    assert bogus.status_code == 400

    # Expired reset token
    with SessionLocal() as db:
        row = db.scalar(select(PasswordResetOTP).where(PasswordResetOTP.user_id == user_id).order_by(PasswordResetOTP.id.desc()))
        row.reset_token_expires_at = utcnow() - timedelta(seconds=5)
        db.commit()

    exp = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": email,
            "reset_token": token,
            "new_password": "ValidStrong@123",
            "confirm_password": "ValidStrong@123",
        },
    )
    assert exp.status_code == 400


def test_rate_limiting_and_missing_smtp_configuration(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "otp_rate_limit_max_requests", 2)
    monkeypatch.setattr(EmailService, "send_password_reset_otp", staticmethod(lambda **kw: None))

    email = "ratelimit@roamyvibes.test"
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    assert client.post("/api/v1/auth/forgot-password", json={"email": email}).status_code == 200
    blocked = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert blocked.status_code == 429

    # Missing SMTP configuration fails honestly without leaking or committing undelivered OTP
    otp_rate_limiter.reset()
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    missing_smtp = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert missing_smtp.status_code == 503

    # Incomplete Gmail configuration (missing password/username) also fails cleanly
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(get_settings(), "smtp_username", "")
    monkeypatch.setattr(get_settings(), "smtp_password", "")
    monkeypatch.setattr(get_settings(), "smtp_from_email", "")
    incomplete_gmail = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert incomplete_gmail.status_code == 503


def test_email_service_smtp_template_and_dispatch(monkeypatch):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            assert user == "mailer@roamyvibes.com"

        def send_message(self, msg):
            sent_messages.append(msg)

    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(s, "smtp_port", 587)
    monkeypatch.setattr(s, "smtp_username", "mailer@roamyvibes.com")
    monkeypatch.setattr(s, "smtp_password", "app-secret")
    monkeypatch.setattr(s, "smtp_from_email", "support@roamyvibes.com")
    monkeypatch.setattr(s, "smtp_use_tls", True)
    monkeypatch.setattr(s, "smtp_use_ssl", False)
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)

    EmailService.send_password_reset_otp(
        to_email="traveler@example.com",
        customer_name="Aarav",
        otp="482913",
        expire_minutes=5,
    )

    assert len(sent_messages) == 1
    msg = sent_messages[0]
    assert msg["Subject"] == "Roamy Vibes – Password Reset Verification Code"
    assert msg["To"] == "traveler@example.com"
    body = msg.get_content()
    assert "Hello," in body
    assert "We received a request to reset your Roamy Vibes account password." in body
    assert "Your verification code is: 482913" in body
    assert "This OTP expires in 5 minutes." in body
    assert "If you did not request this password reset, please ignore this email." in body
    assert "Regards,\nRoamy Vibes Team." in body
