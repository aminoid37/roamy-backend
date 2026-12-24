"""Configurable SMTP email delivery service for transactional auth messages."""
from email.message import EmailMessage
from email.utils import formataddr
import logging
import smtplib
import ssl

from app.config.settings import get_settings
from app.exceptions.errors import ServiceUnavailableError

logger = logging.getLogger("app.email")


class EmailService:
    @staticmethod
    def is_configured() -> bool:
        s = get_settings()
        host = s.smtp_host.strip()
        user = s.smtp_username.strip()
        pwd = s.smtp_password.strip()
        sender = (s.smtp_from_email or s.smtp_username).strip()
        if not host or not sender:
            return False
        if ("gmail" in host.lower() or user) and not (user and pwd):
            return False
        return True

    @staticmethod
    def ensure_configured() -> None:
        if not EmailService.is_configured():
            raise ServiceUnavailableError(
                "Email delivery service is not configured. Please set SMTP_HOST, SMTP_USERNAME, SMTP_PASSWORD (Gmail App Password), and SMTP_FROM_EMAIL in backend/.env."
            )

    @staticmethod
    def send_password_reset_otp(to_email: str, customer_name: str, otp: str, expire_minutes: int) -> None:
        """Send the password reset OTP via configured SMTP without logging sensitive OTP content."""
        EmailService.ensure_configured()
        s = get_settings()

        sender_email = (s.smtp_from_email or s.smtp_username).strip()
        display_name = (s.smtp_from_name or "Roamy Vibes").strip()

        msg = EmailMessage()
        msg["Subject"] = "Roamy Vibes – Password Reset Verification Code"
        msg["From"] = formataddr((display_name, sender_email))
        msg["To"] = to_email
        msg.set_content(
            "Hello,\n\n"
            "We received a request to reset your Roamy Vibes account password.\n\n"
            f"Your verification code is: {otp}\n\n"
            f"This OTP expires in {expire_minutes} minutes.\n\n"
            "If you did not request this password reset, please ignore this email.\n\n"
            "Regards,\n"
            "Roamy Vibes Team.\n"
        )

        try:
            tls_context = ssl.create_default_context()
            if s.smtp_use_ssl:
                with smtplib.SMTP_SSL(
                    s.smtp_host.strip(),
                    s.smtp_port,
                    timeout=s.smtp_timeout_seconds,
                    context=tls_context,
                ) as server:
                    if s.smtp_username:
                        server.login(s.smtp_username.strip(), s.smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(
                    s.smtp_host.strip(),
                    s.smtp_port,
                    timeout=s.smtp_timeout_seconds,
                ) as server:
                    server.ehlo()
                    if s.smtp_use_tls:
                        server.starttls(context=tls_context)
                        server.ehlo()
                    if s.smtp_username:
                        server.login(s.smtp_username.strip(), s.smtp_password)
                    server.send_message(msg)
            logger.info("Password reset verification email dispatched via SMTP to %s", to_email)
        except smtplib.SMTPException as exc:
            logger.warning("SMTP error dispatching verification email to %s: %s", to_email, exc.__class__.__name__)
            raise ServiceUnavailableError("Unable to deliver verification email at the moment. Please try again.")
        except OSError as exc:
            logger.warning("Network error connecting to SMTP host: %s", exc.__class__.__name__)
            raise ServiceUnavailableError("Unable to reach email server at the moment. Please try again.")
