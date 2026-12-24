"""
Group Tour Automation Engine.
Scheduled background checks and jobs:
- Release expired holds
- Remind holders 6 hours before expiry
- Alert managers at T-14 days for departures under min_group_size
- Mark GUARANTEED and notify travellers when min group reached
- Promote waitlist
- Send T-7 and T-1 travel briefings
- Close sales at cutoff
- Mark COMPLETED after end_date
All jobs are idempotent and support a controllable reference clock.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Any
from sqlalchemy.orm import Session
from sqlalchemy import select, and_, or_

from app.config.settings import get_settings
from app.models import (
    Departure, Booking, SeatHold, Waitlist, User, TourLeader, Package
)
from app.models.enums import Role, BookingStatus
from app.models.message_log import MessageLog
from app.services.departure_service import (
    get_active_holds_count,
    compute_available_seats,
    promote_waitlist_for_departure,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_CLOSED,
    STATUS_GUARANTEED,
)
from app.services.notification_service import NotificationAdapter


def release_expired_holds_job(db: Session, ref_time: datetime | None = None) -> int:
    """Expires holds past their expires_at and triggers waitlist promotion."""
    now = ref_time or datetime.now(timezone.utc)
    # Handle naive vs aware comparison safely
    active_holds = db.scalars(
        select(SeatHold).where(SeatHold.status == "ACTIVE")
    ).all()

    expired_count = 0
    affected_dep_ids = set()

    for h in active_holds:
        exp = h.expires_at if h.expires_at.tzinfo else h.expires_at.replace(tzinfo=timezone.utc)
        if exp <= now:
            h.status = "EXPIRED"
            expired_count += 1
            affected_dep_ids.add(h.departure_id)

    if expired_count > 0:
        db.commit()
        for dep_id in affected_dep_ids:
            try:
                promote_waitlist_for_departure(db, dep_id)
            except Exception:
                pass

    return expired_count


def remind_holders_before_expiry_job(db: Session, ref_time: datetime | None = None) -> int:
    """Sends a reminder to seat holders between 6 hours and expiry."""
    now = ref_time or datetime.now(timezone.utc)
    threshold = now + timedelta(hours=6)

    active_holds = db.scalars(
        select(SeatHold).where(SeatHold.status == "ACTIVE")
    ).all()

    reminded_count = 0
    for h in active_holds:
        exp = h.expires_at if h.expires_at.tzinfo else h.expires_at.replace(tzinfo=timezone.utc)
        # If expiring within the next 6 hours and not yet expired
        if now < exp <= threshold:
            recipient = None
            if h.user and (h.user.mobile or h.user.email):
                recipient = h.user.mobile or h.user.email
            elif h.session_id:
                recipient = f"session_{h.session_id}"

            if not recipient:
                continue

            dep = h.departure
            pkg_title = dep.package.title if dep and dep.package else "your tour"
            hours_left = max(1, int((exp - now).total_seconds() // 3600))

            content = (
                f"Reminder: Your hold for {h.seats} seat(s) on '{pkg_title}' (Departure {dep.start_date if dep else ''}) "
                f"will expire in {hours_left} hour(s). Complete your reservation now to keep your seats."
            )

            sent = NotificationAdapter.log_and_send(
                db=db,
                recipient=recipient,
                channel="SMS" if "@" not in recipient else "EMAIL",
                message_type="HOLD_REMINDER_6H",
                content=content,
                reference_id=f"hold_{h.id}_6h",
                ref_time=now,
            )
            if sent:
                reminded_count += 1

    return reminded_count


def check_departures_at_risk_t14_job(db: Session, ref_time: datetime | None = None) -> list[dict]:
    """
    At T-14 days before start_date, alert managers if departure has not reached min_group_size.
    Provides [Cancel] / [Extend] / [Merge] suggestions.
    """
    now = ref_time or datetime.now(timezone.utc)
    today = now.date() if isinstance(now, datetime) else date.today()
    target_cutoff = today + timedelta(days=14)

    # Departures starting within next 14 days that have not met min_group_size
    stmt = select(Departure).where(
        Departure.is_active == True,
        Departure.start_date > today,
        Departure.start_date <= target_cutoff,
    )
    deps = db.scalars(stmt).all()

    managers = db.scalars(
        select(User).where(
            User.role.in_([Role.ADMIN, Role.SUPER_ADMIN]),
            User.is_active == True,
        )
    ).all()

    at_risk_list = []
    for dep in deps:
        if getattr(dep, "status", None) == STATUS_CANCELLED:
            continue

        if dep.booked < dep.min_group_size:
            pkg_title = dep.package.title if dep.package else "Tour"
            days_to_start = (dep.start_date - today).days

            alert_info = {
                "departure_id": dep.id,
                "package_title": pkg_title,
                "start_date": str(dep.start_date),
                "departure_city": dep.departure_city,
                "booked": dep.booked,
                "min_group_size": dep.min_group_size,
                "days_to_start": days_to_start,
                "suggestions": [
                    {"action": "CANCEL", "label": "Cancel Departure and refund/move travellers"},
                    {"action": "EXTEND", "label": "Extend booking cutoff date"},
                    {"action": "MERGE", "label": "Merge travellers into alternate date"},
                ],
            }
            at_risk_list.append(alert_info)

            # Alert each manager idempotently
            for mgr in managers:
                recipient = mgr.email or mgr.mobile
                if not recipient:
                    continue

                content = (
                    f"⚠️ DEPARTURE AT RISK: '{pkg_title}' from {dep.departure_city} on {dep.start_date} (T-{days_to_start} days). "
                    f"Only {dep.booked}/{dep.min_group_size} booked. Recommended Actions: [Cancel], [Extend Cutoff], or [Merge]."
                )

                NotificationAdapter.log_and_send(
                    db=db,
                    recipient=recipient,
                    channel="EMAIL" if "@" in recipient else "SMS",
                    message_type="AT_RISK_ALERT",
                    content=content,
                    reference_id=f"dep_{dep.id}_at_risk_t14",
                    ref_time=now,
                    bypass_quiet_hours=True,  # Manager alerts bypass quiet hours
                )

    return at_risk_list


def mark_guaranteed_and_notify_travellers_job(db: Session, ref_time: datetime | None = None) -> int:
    """
    When booked >= min_group_size, notify all confirmed travellers that tour is 100% Guaranteed.
    """
    now = ref_time or datetime.now(timezone.utc)
    today = now.date() if isinstance(now, datetime) else date.today()

    stmt = select(Departure).where(
        Departure.is_active == True,
        Departure.start_date >= today,
    )
    deps = db.scalars(stmt).all()

    notified_count = 0
    for dep in deps:
        if getattr(dep, "status", None) == STATUS_CANCELLED:
            continue

        if dep.booked >= dep.min_group_size:
            # Query confirmed bookings on this departure
            bookings = db.scalars(
                select(Booking).where(
                    Booking.departure_id == dep.id,
                    Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID]),
                )
            ).all()

            pkg_title = dep.package.title if dep.package else "Group Tour"

            for b in bookings:
                user = db.get(User, b.customer_id)
                recipient = user.mobile if user and user.mobile else (user.email if user else None)
                if not recipient:
                    continue

                content = (
                    f"🎉 Great news! Your group tour for '{pkg_title}' departing {dep.start_date} from {dep.departure_city} "
                    f"has reached minimum group size and is now 100% GUARANTEED TO RUN! Ref: {b.reference}."
                )

                sent = NotificationAdapter.log_and_send(
                    db=db,
                    recipient=recipient,
                    channel="SMS" if "@" not in recipient else "EMAIL",
                    message_type="GUARANTEED_NOTICE",
                    content=content,
                    reference_id=f"dep_{dep.id}_guaranteed_{b.id}",
                    ref_time=now,
                )
                if sent:
                    notified_count += 1

    return notified_count


def promote_all_waitlists_job(db: Session) -> int:
    """Promotes any waiting customers across all departures that currently have available seats."""
    departures = db.scalars(
        select(Departure).where(
            Departure.is_active == True,
            Departure.start_date >= date.today(),
        )
    ).all()

    promoted_total = 0
    for dep in departures:
        res = promote_waitlist_for_departure(db, dep.id)
        if res:
            promoted_total += 1
    return promoted_total


def send_travel_briefings_job(db: Session, ref_time: datetime | None = None) -> dict:
    """
    Sends T-7 pre-trip briefing and T-1 final departure reporting instructions to travellers.
    """
    now = ref_time or datetime.now(timezone.utc)
    today = now.date() if isinstance(now, datetime) else date.today()
    t7_date = today + timedelta(days=7)
    t1_date = today + timedelta(days=1)

    t7_deps = db.scalars(select(Departure).where(Departure.start_date == t7_date, Departure.is_active == True)).all()
    t1_deps = db.scalars(select(Departure).where(Departure.start_date == t1_date, Departure.is_active == True)).all()

    t7_sent = 0
    t1_sent = 0

    # T-7 Briefings
    for dep in t7_deps:
        if getattr(dep, "status", None) == STATUS_CANCELLED:
            continue
        pkg_title = dep.package.title if dep.package else "Tour"
        tl_name = dep.tour_leader.name if dep.tour_leader else "Your Roamy Vibes Guide"

        bookings = db.scalars(
            select(Booking).where(
                Booking.departure_id == dep.id,
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID]),
            )
        ).all()

        for b in bookings:
            user = db.get(User, b.customer_id)
            recipient = user.mobile if user and user.mobile else (user.email if user else None)
            if not recipient:
                continue

            content = (
                f"✈️ T-7 Days to your trip! '{pkg_title}' leaves on {dep.start_date} from {dep.departure_city}. "
                f"Tour Leader: {tl_name}. Please ensure your ID proofs and luggage are ready."
            )
            if NotificationAdapter.log_and_send(
                db=db,
                recipient=recipient,
                channel="SMS" if "@" not in recipient else "EMAIL",
                message_type="TRAVEL_BRIEFING_T7",
                content=content,
                reference_id=f"dep_{dep.id}_t7_{b.id}",
                ref_time=now,
            ):
                t7_sent += 1

    # T-1 Final Instructions
    for dep in t1_deps:
        if getattr(dep, "status", None) == STATUS_CANCELLED:
            continue
        pkg_title = dep.package.title if dep.package else "Tour"
        tl_name = dep.tour_leader.name if dep.tour_leader else "Guide"

        bookings = db.scalars(
            select(Booking).where(
                Booking.departure_id == dep.id,
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID]),
            )
        ).all()

        for b in bookings:
            user = db.get(User, b.customer_id)
            recipient = user.mobile if user and user.mobile else (user.email if user else None)
            if not recipient:
                continue

            content = (
                f"🚨 T-1 Day Reminder: '{pkg_title}' starts tomorrow ({dep.start_date}) in {dep.departure_city}! "
                f"Meeting point check-in starts 2 hours prior. Contact {tl_name} or support@roamyvibes.com for assistance."
            )
            if NotificationAdapter.log_and_send(
                db=db,
                recipient=recipient,
                channel="SMS" if "@" not in recipient else "EMAIL",
                message_type="TRAVEL_BRIEFING_T1",
                content=content,
                reference_id=f"dep_{dep.id}_t1_{b.id}",
                ref_time=now,
            ):
                t1_sent += 1

    return {"t7_sent": t7_sent, "t1_sent": t1_sent}


def close_sales_at_cutoff_job(db: Session, ref_date: date | None = None) -> int:
    """Closes sales for departures entering the cutoff window."""
    today = ref_date or date.today()
    settings = get_settings()
    cutoff_date = today + timedelta(days=settings.sales_cutoff_days)

    stmt = select(Departure).where(
        Departure.is_active == True,
        Departure.sales_closed == False,
        Departure.start_date <= cutoff_date,
    )
    deps = db.scalars(stmt).all()
    closed_count = 0
    for dep in deps:
        if getattr(dep, "status", None) != STATUS_CANCELLED:
            dep.sales_closed = True
            closed_count += 1
    if closed_count > 0:
        db.commit()
    return closed_count


def mark_completed_after_end_date_job(db: Session, ref_date: date | None = None) -> int:
    """Marks departures as COMPLETED once their end_date (or start_date) has passed."""
    today = ref_date or date.today()

    stmt = select(Departure).where(
        Departure.is_active == True,
    )
    deps = db.scalars(stmt).all()
    completed_count = 0
    for dep in deps:
        effective_end = dep.end_date or dep.start_date
        if effective_end < today and getattr(dep, "status", None) != STATUS_COMPLETED:
            if getattr(dep, "status", None) != STATUS_CANCELLED:
                dep.status = STATUS_COMPLETED
                dep.sales_closed = True
                completed_count += 1
    if completed_count > 0:
        db.commit()
    return completed_count


def run_all_group_checks(db: Session, reference_time: datetime | None = None) -> dict[str, Any]:
    """
    Master runner executing all group departure automated checks.
    Supports controllable reference_time clock for testing, simulation, and scheduled runners.
    """
    ref_dt = reference_time or datetime.now(timezone.utc)
    ref_d = ref_dt.date()

    expired_holds = release_expired_holds_job(db, ref_time=ref_dt)
    reminded_holds = remind_holders_before_expiry_job(db, ref_time=ref_dt)
    at_risk = check_departures_at_risk_t14_job(db, ref_time=ref_dt)
    guaranteed_notices = mark_guaranteed_and_notify_travellers_job(db, ref_time=ref_dt)
    promoted_waitlist = promote_all_waitlists_job(db)
    briefings = send_travel_briefings_job(db, ref_time=ref_dt)
    sales_closed = close_sales_at_cutoff_job(db, ref_date=ref_d)
    completed_deps = mark_completed_after_end_date_job(db, ref_date=ref_d)

    return {
        "reference_time": ref_dt.isoformat(),
        "expired_holds": expired_holds,
        "reminded_holds": reminded_holds,
        "at_risk_departures_count": len(at_risk),
        "at_risk_departures": at_risk,
        "guaranteed_notices_sent": guaranteed_notices,
        "waitlist_promotions": promoted_waitlist,
        "briefings_t7_sent": briefings["t7_sent"],
        "briefings_t1_sent": briefings["t1_sent"],
        "sales_closed_count": sales_closed,
        "completed_departures_count": completed_deps,
    }
