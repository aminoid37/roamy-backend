"""Notification adapter (mock/extensible) for customer & staff alerts."""
import logging
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from sqlalchemy import select

logger = logging.getLogger("notifications")


class NotificationAdapter:
    @staticmethod
    def is_quiet_hours(dt: datetime | None = None) -> bool:
        """
        Quiet hours standard: 22:00 (10 PM) to 08:00 (8 AM).
        """
        if dt is None:
            dt = datetime.now()
        hour = dt.hour
        return hour >= 22 or hour < 8

    @staticmethod
    def send_email(to_email: str, subject: str, body: str) -> bool:
        msg = f"[EMAIL DISPATCH] To: {to_email} | Subject: {subject} | Body: {body}"
        logger.info(msg)
        print(msg)
        return True

    @staticmethod
    def send_sms(to_mobile: str, text: str) -> bool:
        msg = f"[SMS DISPATCH] To: {to_mobile} | Text: {text}"
        logger.info(msg)
        print(msg)
        return True

    @staticmethod
    def send_whatsapp(to_mobile: str, text: str) -> bool:
        msg = f"[WHATSAPP DISPATCH] To: {to_mobile} | Message: {text}"
        logger.info(msg)
        print(msg)
        return True

    @staticmethod
    def log_and_send(
        db: Session,
        recipient: str,
        channel: str,
        message_type: str,
        content: str,
        reference_id: str | None = None,
        ref_time: datetime | None = None,
        bypass_quiet_hours: bool = False,
    ) -> bool:
        """
        Idempotent dispatcher:
        1. Checks if (recipient, message_type, reference_id) already exists in MessageLog.
        2. Checks quiet hours (unless bypass_quiet_hours is True).
        3. Dispatches via channel and records in MessageLog.
        """
        from app.models.message_log import MessageLog

        now = ref_time or datetime.now(timezone.utc)

        # 1. Idempotency check
        existing = db.scalars(
            select(MessageLog).where(
                MessageLog.recipient == recipient,
                MessageLog.message_type == message_type,
                MessageLog.reference_id == reference_id,
                MessageLog.status == "SENT",
            )
        ).first()

        if existing:
            return False  # Already sent, guarantee idempotency

        # 2. Quiet hours check
        if not bypass_quiet_hours and NotificationAdapter.is_quiet_hours(now):
            skipped = MessageLog(
                recipient=recipient,
                channel=channel,
                message_type=message_type,
                reference_id=reference_id,
                content=content,
                status="SKIPPED_QUIET_HOURS",
            )
            db.add(skipped)
            db.commit()
            return False

        # 3. Dispatch
        if channel == "SMS":
            NotificationAdapter.send_sms(recipient, content)
        elif channel == "EMAIL":
            NotificationAdapter.send_email(recipient, f"Roamy Vibes Update: {message_type}", content)
        elif channel == "WHATSAPP":
            NotificationAdapter.send_whatsapp(recipient, content)

        log_row = MessageLog(
            recipient=recipient,
            channel=channel,
            message_type=message_type,
            reference_id=reference_id,
            content=content,
            status="SENT",
        )
        db.add(log_row)
        db.commit()
        return True

    @staticmethod
    def send_departure_cancellation(
        customer_email: str,
        customer_name: str,
        departure_city: str,
        start_date: str,
        package_title: str,
        reason: str,
        refund_amount_paise: int = 0,
    ) -> bool:
        amount_inr = refund_amount_paise / 100.0
        msg = (
            f"[NOTIFICATION DISPATCH] To: {customer_email} ({customer_name}) | "
            f"Subject: Important Update: Your Tour Departure for '{package_title}' from {departure_city} on {start_date} has been cancelled | "
            f"Reason: {reason} | Refund initiated: INR {amount_inr:,.2f}"
        )
        logger.warning(msg)
        print(msg)
        return True

    @staticmethod
    def send_waitlist_notification(customer_email: str, customer_name: str, package_title: str, departure_date: str) -> bool:
        msg = (
            f"[NOTIFICATION DISPATCH] To: {customer_email} ({customer_name}) | "
            f"Subject: Seats are now available for '{package_title}' departing {departure_date}!"
        )
        logger.info(msg)
        print(msg)
        return True
