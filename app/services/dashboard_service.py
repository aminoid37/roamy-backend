from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import select, func, and_, or_

from app.models import User, Departure, Package, TourLeader, SeatHold, Waitlist, Lead
from app.repositories.booking_repository import BookingRepository
from app.repositories.lead_repository import LeadRepository
from app.utils.permissions import has_permission


def stats(db: Session, user: User) -> dict:
    leads = LeadRepository(db)
    own_only = not has_permission(user.role, "lead.view_all")
    by_status = leads.count_by_status(assigned_to=user.id if own_only else None)
    total = sum(by_status.values())
    converted = by_status.get("BOOKED", 0)
    bookings, revenue = BookingRepository(db).totals()

    today = date.today()
    cutoff_14 = today + timedelta(days=14)
    week_7 = today + timedelta(days=7)

    # Departures at risk (within 14 days, booked < min_group_size)
    at_risk_stmt = select(Departure).where(
        Departure.is_active == True,
        Departure.start_date > today,
        Departure.start_date <= cutoff_14,
    )
    upcoming_14 = db.scalars(at_risk_stmt).all()
    departures_at_risk = []
    for dep in upcoming_14:
        if getattr(dep, "status", None) != "CANCELLED" and dep.booked < dep.min_group_size:
            pkg_title = dep.package.title if dep.package else "Tour"
            departures_at_risk.append({
                "id": dep.id,
                "package_title": pkg_title,
                "start_date": str(dep.start_date),
                "departure_city": dep.departure_city,
                "booked": dep.booked,
                "min_group_size": dep.min_group_size,
                "capacity": dep.capacity,
                "days_to_start": (dep.start_date - today).days,
                "suggestions": ["Cancel", "Extend", "Merge"],
            })

    # Departures starting this week (next 7 days)
    starting_stmt = select(Departure).where(
        Departure.is_active == True,
        Departure.start_date >= today,
        Departure.start_date <= week_7,
    ).order_by(Departure.start_date.asc())
    starting_deps = db.scalars(starting_stmt).all()
    starting_this_week = []
    for dep in starting_deps:
        if getattr(dep, "status", None) != "CANCELLED":
            pkg_title = dep.package.title if dep.package else "Tour"
            fill_rate = round((dep.booked / dep.capacity) * 100, 1) if dep.capacity > 0 else 0.0
            starting_this_week.append({
                "id": dep.id,
                "package_title": pkg_title,
                "start_date": str(dep.start_date),
                "departure_city": dep.departure_city,
                "booked": dep.booked,
                "capacity": dep.capacity,
                "fill_rate_percent": fill_rate,
                "tour_leader_name": dep.tour_leader.name if dep.tour_leader else "Unassigned",
                "status": getattr(dep, "status", "OPEN"),
            })

    # Needs Attention (Group Tours) calculations
    now_utc = datetime.now(timezone.utc)
    in_6_hours = now_utc + timedelta(hours=6)
    in_3_days = today + timedelta(days=3)

    # 1. Departures under min group within 14 days
    under_min_group_count = len(departures_at_risk)

    # 2. Holds expiring within 6 hours
    holds_exp_stmt = select(func.count(SeatHold.id)).where(
        SeatHold.status == "ACTIVE",
        SeatHold.expires_at > now_utc,
        SeatHold.expires_at <= in_6_hours,
    )
    holds_expiring_count = db.scalar(holds_exp_stmt) or 0

    # 3. Unassigned requests & enquiries
    unassigned_req_stmt = select(func.count(Lead.id)).where(
        Lead.assigned_to.is_(None),
        Lead.status == "NEW",
    )
    unassigned_requests_count = db.scalar(unassigned_req_stmt) or 0

    # 4. Departures with no tour leader
    no_leader_stmt = select(func.count(Departure.id)).where(
        Departure.is_active == True,
        Departure.start_date >= today,
        getattr(Departure, "status", "OPEN") != "CANCELLED",
        Departure.tour_leader_id.is_(None),
    )
    no_tour_leader_count = db.scalar(no_leader_stmt) or 0

    # 5. Early bird ending within 3 days
    early_bird_stmt = select(func.count(Departure.id)).where(
        Departure.is_active == True,
        Departure.early_bird_until.is_not(None),
        Departure.early_bird_until >= today,
        Departure.early_bird_until <= in_3_days,
    )
    early_bird_ending_count = db.scalar(early_bird_stmt) or 0

    # 6. Sold-out departures with a waitlist
    sold_out_deps = db.scalars(
        select(Departure).where(
            Departure.is_active == True,
            Departure.start_date >= today,
            (Departure.capacity - Departure.booked - Departure.blocked_seats) <= 0,
        )
    ).all()
    sold_out_ids = [d.id for d in sold_out_deps]
    sold_out_with_waitlist_count = 0
    if sold_out_ids:
        wl_deps_stmt = select(Waitlist.departure_id).distinct().where(
            Waitlist.departure_id.in_(sold_out_ids),
            Waitlist.status == "WAITING",
        )
        sold_out_with_waitlist_count = len(db.scalars(wl_deps_stmt).all())

    attention_items = [
        {
            "key": "under_min_group",
            "label": "Departures under minimum group size (within 14 days)",
            "count": under_min_group_count,
            "link": "/admin/departures?status=risk",
            "severity": "high",
        },
        {
            "key": "holds_expiring",
            "label": "Seat holds expiring within 6 hours",
            "count": holds_expiring_count,
            "link": "/admin/departures?has_holds=true",
            "severity": "medium",
        },
        {
            "key": "unassigned_requests",
            "label": "Unassigned group requests & customer enquiries",
            "count": unassigned_requests_count,
            "link": "/admin/group-requests?unassigned=true",
            "severity": "medium",
        },
        {
            "key": "no_tour_leader",
            "label": "Upcoming departures with no tour leader assigned",
            "count": no_tour_leader_count,
            "link": "/admin/departures?leader=unassigned",
            "severity": "low",
        },
        {
            "key": "early_bird_ending",
            "label": "Early bird pricing ending within 3 days",
            "count": early_bird_ending_count,
            "link": "/admin/departures?early_bird=ending",
            "severity": "low",
        },
        {
            "key": "sold_out_waitlist",
            "label": "Sold-out departures with active waitlist entries",
            "count": sold_out_with_waitlist_count,
            "link": "/admin/group-requests?tab=waitlist",
            "severity": "info",
        },
    ]

    total_attention_count = sum(it["count"] for it in attention_items)

    return {
        "total_enquiries": total,
        "new_leads": by_status.get("NEW", 0),
        "converted_leads": converted,
        "pending_followups": by_status.get("CONTACTED", 0) + by_status.get("QUALIFIED", 0),
        "total_bookings": 0 if own_only else bookings,
        "revenue": 0 if own_only else revenue,
        "conversion_rate": round(converted / total * 100, 1) if total else 0.0,
        "leads_by_status": by_status,
        "departures_at_risk": departures_at_risk,
        "departures_at_risk_count": len(departures_at_risk),
        "starting_this_week": starting_this_week,
        "starting_this_week_count": len(starting_this_week),
        "needs_attention": {
            "total_count": total_attention_count,
            "items": attention_items,
        },
    }
