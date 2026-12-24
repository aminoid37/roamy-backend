from datetime import date, datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AdminNotificationRead,
    Booking,
    Departure,
    GroupRequest,
    Lead,
    SeatHold,
    User,
)
from app.utils.permissions import has_permission


def _collect_operational_notifications(db: Session, user: User) -> list[dict]:
    items: list[dict] = []
    today = date.today()
    cutoff_14 = today + timedelta(days=14)
    now_utc = datetime.now(timezone.utc)
    in_6_hours = now_utc + timedelta(hours=6)

    own_only = not has_permission(user.role, "lead.view_all")

    # 1. Recent Leads (NEW)
    lead_stmt = select(Lead).where(Lead.status == "NEW")
    if own_only:
        lead_stmt = lead_stmt.where(Lead.assigned_to == user.id)
    for lead in db.scalars(lead_stmt.order_by(Lead.id.desc()).limit(10)).all():
        items.append({
            "key": f"lead:{lead.id}",
            "type": "LEAD",
            "title": f"New Lead: {lead.name}",
            "message": f"{lead.destination or 'General Enquiry'} · {lead.source}",
            "link": "/admin/leads",
            "severity": "medium",
            "created_at": lead.created_at.isoformat() if lead.created_at else None,
        })

    # 2. Group Requests & Bookings & Departures (full-access staff)
    if not own_only:
        for req in db.scalars(select(GroupRequest).order_by(GroupRequest.id.desc()).limit(10)).all():
            items.append({
                "key": f"group_request:{req.id}",
                "type": "GROUP_REQUEST",
                "title": f"Group Request: {req.destination}",
                "message": f"{req.name} · {req.people} traveller(s)",
                "link": "/admin/group-requests",
                "severity": "medium",
                "created_at": req.created_at.isoformat() if req.created_at else None,
            })

        for booking in db.scalars(select(Booking).order_by(Booking.id.desc()).limit(10)).all():
            pkg_title = booking.package.title if booking.package else "Package"
            items.append({
                "key": f"booking:{booking.id}",
                "type": "BOOKING",
                "title": f"Booking {booking.reference}",
                "message": f"{pkg_title} · {booking.status}",
                "link": "/admin/bookings",
                "severity": "info",
                "created_at": booking.created_at.isoformat() if booking.created_at else None,
            })

        upcoming_deps = db.scalars(
            select(Departure)
            .where(
                Departure.is_active == True,
                Departure.start_date >= today,
                Departure.status != "CANCELLED",
            )
            .order_by(Departure.start_date.asc())
        ).all()
        for dep in upcoming_deps:
            pkg_title = dep.package.title if dep.package else "Tour"
            if dep.start_date > today and dep.start_date <= cutoff_14 and dep.booked < dep.min_group_size:
                items.append({
                    "key": f"departure_risk:{dep.id}",
                    "type": "DEPARTURE_RISK",
                    "title": "Departure Under Min Size",
                    "message": f"{pkg_title} ({dep.start_date}) · {dep.booked}/{dep.min_group_size} booked",
                    "link": f"/admin/departures/{dep.id}",
                    "severity": "high",
                    "created_at": dep.updated_at.isoformat() if dep.updated_at else None,
                })
            if dep.tour_leader_id is None:
                items.append({
                    "key": f"departure_no_leader:{dep.id}",
                    "type": "DEPARTURE_LEADER",
                    "title": "Tour Leader Unassigned",
                    "message": f"{pkg_title} ({dep.start_date}) · {dep.departure_city}",
                    "link": f"/admin/departures/{dep.id}",
                    "severity": "low",
                    "created_at": dep.updated_at.isoformat() if dep.updated_at else None,
                })

        holds = db.scalars(
            select(SeatHold).where(
                SeatHold.status == "ACTIVE",
                SeatHold.expires_at > now_utc,
                SeatHold.expires_at <= in_6_hours,
            )
        ).all()
        for hold in holds:
            items.append({
                "key": f"seat_hold:{hold.id}",
                "type": "SEAT_HOLD",
                "title": "Seat Hold Expiring Soon",
                "message": f"{hold.seats} seat(s) · Departure #{hold.departure_id}",
                "link": f"/admin/departures/{hold.departure_id}",
                "severity": "medium",
                "created_at": hold.created_at.isoformat() if hold.created_at else None,
            })

    return items


def list_notifications(db: Session, user: User) -> dict:
    raw_items = _collect_operational_notifications(db, user)
    read_keys = set(
        db.scalars(
            select(AdminNotificationRead.notification_key).where(
                AdminNotificationRead.user_id == user.id
            )
        ).all()
    )
    items = [{**item, "is_read": item["key"] in read_keys} for item in raw_items]
    items.sort(key=lambda x: x["is_read"])
    unread_count = sum(1 for it in items if not it["is_read"])
    return {
        "unread_count": unread_count,
        "total_count": len(items),
        "items": items,
    }


def mark_notification_read(db: Session, user: User, notification_key: str) -> dict:
    clean_key = (notification_key or "").strip()
    if clean_key:
        existing = db.scalars(
            select(AdminNotificationRead).where(
                AdminNotificationRead.user_id == user.id,
                AdminNotificationRead.notification_key == clean_key,
            )
        ).first()
        if not existing:
            try:
                db.add(AdminNotificationRead(user_id=user.id, notification_key=clean_key))
                db.commit()
            except IntegrityError:
                db.rollback()
    snapshot = list_notifications(db, user)
    return {
        "notification_key": clean_key,
        "is_read": True,
        "unread_count": snapshot["unread_count"],
    }


def mark_all_notifications_read(db: Session, user: User) -> dict:
    raw_items = _collect_operational_notifications(db, user)
    all_keys = {it["key"] for it in raw_items}
    if all_keys:
        already_read = set(
            db.scalars(
                select(AdminNotificationRead.notification_key).where(
                    AdminNotificationRead.user_id == user.id,
                    AdminNotificationRead.notification_key.in_(all_keys),
                )
            ).all()
        )
        missing_keys = all_keys - already_read
        for key in missing_keys:
            db.add(AdminNotificationRead(user_id=user.id, notification_key=key))
        if missing_keys:
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
    snapshot = list_notifications(db, user)
    return {
        "marked_count": len(all_keys),
        "unread_count": snapshot["unread_count"],
        "items": snapshot["items"],
    }
