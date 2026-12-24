"""
Reports service for Group Departures.
Metrics:
- Fill rate per departure
- Seats sold by month & destination
- Revenue per departure
- Waitlist size
- Hold-to-booking conversion rate
- Cancellations
- Departures at risk (under min group size)
- Top tags
- CSV export
"""
import io
import csv
from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import select, func, and_, or_

from app.models import (
    Departure, Booking, SeatHold, Waitlist, Package, Destination, TourLeader
)
from app.models.enums import BookingStatus
from app.services.departure_service import compute_available_seats, get_active_holds_count


def get_group_departures_report(
    db: Session,
    from_date: date | None = None,
    to_date: date | None = None,
    destination_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict:
    from_date = from_date or date_from
    to_date = to_date or date_to
    today = date.today()
    cutoff_14 = today + timedelta(days=14)

    # Base query for departures
    stmt = select(Departure).join(Departure.package)
    if from_date:
        stmt = stmt.where(Departure.start_date >= from_date)
    if to_date:
        stmt = stmt.where(Departure.start_date <= to_date)
    if destination_id:
        stmt = stmt.where(Package.destination_id == destination_id)

    departures = db.scalars(stmt).all()

    total_capacity = 0
    total_booked = 0
    total_revenue_paise = 0
    total_waitlist = 0
    departures_at_risk_count = 0

    departure_rows = []
    seats_by_month_map: dict[str, dict] = {}
    seats_by_dest_map: dict[str, dict] = {}
    tags_count_map: dict[str, dict] = {}

    dep_ids = [d.id for d in departures]

    # Batch revenue from bookings
    rev_by_dep: dict[int, int] = {}
    cancels_by_dep: dict[int, int] = {}
    if dep_ids:
        b_stmt = select(
            Booking.departure_id,
            func.coalesce(func.sum(Booking.total_amount), 0).label("revenue"),
            func.count(Booking.id).label("total_bookings"),
        ).where(
            Booking.departure_id.in_(dep_ids),
            Booking.status != BookingStatus.CANCELLED,
        ).group_by(Booking.departure_id)
        for r in db.execute(b_stmt).all():
            rev_by_dep[r.departure_id] = int(r.revenue)

        cancel_stmt = select(
            Booking.departure_id,
            func.count(Booking.id).label("cancelled_count"),
        ).where(
            Booking.departure_id.in_(dep_ids),
            Booking.status == BookingStatus.CANCELLED,
        ).group_by(Booking.departure_id)
        for r in db.execute(cancel_stmt).all():
            cancels_by_dep[r.departure_id] = int(r.cancelled_count)

    # Batch waitlist count
    wl_by_dep: dict[int, int] = {}
    if dep_ids:
        wl_stmt = select(
            Waitlist.departure_id,
            func.coalesce(func.sum(Waitlist.seats), 0).label("wl_seats"),
        ).where(
            Waitlist.departure_id.in_(dep_ids),
            Waitlist.status.in_(["WAITING", "NOTIFIED"]),
        ).group_by(Waitlist.departure_id)
        for r in db.execute(wl_stmt).all():
            wl_by_dep[r.departure_id] = int(r.wl_seats)

    # Batch hold conversion
    total_holds_count = 0
    converted_holds_count = 0
    if dep_ids:
        h_stmt = select(
            SeatHold.status,
            func.count(SeatHold.id).label("cnt"),
        ).where(
            SeatHold.departure_id.in_(dep_ids)
        ).group_by(SeatHold.status)
        for r in db.execute(h_stmt).all():
            total_holds_count += int(r.cnt)
            if r.status == "CONVERTED":
                converted_holds_count += int(r.cnt)

    for dep in departures:
        total_capacity += dep.capacity
        total_booked += dep.booked
        dep_rev = rev_by_dep.get(dep.id, 0)
        total_revenue_paise += dep_rev
        dep_wl = wl_by_dep.get(dep.id, 0)
        total_waitlist += dep_wl

        fill_rate = round((dep.booked / dep.capacity) * 100, 1) if dep.capacity > 0 else 0.0
        is_at_risk = (
            dep.is_active and
            getattr(dep, "status", None) != "CANCELLED" and
            dep.booked < dep.min_group_size and
            today <= dep.start_date <= cutoff_14
        )
        if is_at_risk:
            departures_at_risk_count += 1

        pkg = dep.package
        dest_name = pkg.destination.name if pkg and pkg.destination else "Unassigned"
        month_str = dep.start_date.strftime("%Y-%m")

        # Aggregate seats by month
        if month_str not in seats_by_month_map:
            seats_by_month_map[month_str] = {"month": month_str, "seats_sold": 0, "revenue_inr": 0.0}
        seats_by_month_map[month_str]["seats_sold"] += dep.booked
        seats_by_month_map[month_str]["revenue_inr"] += dep_rev / 100.0

        # Aggregate seats by destination
        if dest_name not in seats_by_dest_map:
            seats_by_dest_map[dest_name] = {"destination": dest_name, "seats_sold": 0, "revenue_inr": 0.0}
        seats_by_dest_map[dest_name]["seats_sold"] += dep.booked
        seats_by_dest_map[dest_name]["revenue_inr"] += dep_rev / 100.0

        # Aggregate top tags
        for t in (dep.tags or []):
            if t not in tags_count_map:
                tags_count_map[t] = {"tag": t, "departures_count": 0, "seats_sold": 0}
            tags_count_map[t]["departures_count"] += 1
            tags_count_map[t]["seats_sold"] += dep.booked

        departure_rows.append({
            "id": dep.id,
            "package_title": pkg.title if pkg else "Tour",
            "destination": dest_name,
            "departure_city": dep.departure_city,
            "start_date": str(dep.start_date),
            "end_date": str(dep.end_date or dep.start_date),
            "capacity": dep.capacity,
            "booked": dep.booked,
            "seats_left": max(0, dep.capacity - dep.booked),
            "fill_rate_percent": fill_rate,
            "min_group_size": dep.min_group_size,
            "revenue_inr": round(dep_rev / 100.0, 2),
            "waitlist_count": dep_wl,
            "cancelled_bookings": cancels_by_dep.get(dep.id, 0),
            "is_at_risk": is_at_risk,
            "status": getattr(dep, "status", "OPEN"),
            "tour_leader_name": dep.tour_leader.name if dep.tour_leader else "Unassigned",
            "tags": dep.tags or [],
        })

    overall_fill_rate = round((total_booked / total_capacity) * 100, 1) if total_capacity > 0 else 0.0
    hold_conversion_rate = round((converted_holds_count / total_holds_count) * 100, 1) if total_holds_count > 0 else 0.0
    total_cancellations = sum(cancels_by_dep.values())

    return {
        "summary": {
            "total_departures": len(departures),
            "total_capacity": total_capacity,
            "total_booked_seats": total_booked,
            "overall_fill_rate_percent": overall_fill_rate,
            "total_revenue_inr": round(total_revenue_paise / 100.0, 2),
            "total_waitlist_seats": total_waitlist,
            "hold_to_booking_conversion_rate": hold_conversion_rate,
            "total_holds_count": total_holds_count,
            "converted_holds_count": converted_holds_count,
            "total_cancellations": total_cancellations,
            "departures_at_risk_count": departures_at_risk_count,
        },
        "departures": departure_rows,
        "seats_by_month": sorted(seats_by_month_map.values(), key=lambda x: x["month"]),
        "seats_by_destination": sorted(seats_by_dest_map.values(), key=lambda x: x["seats_sold"], reverse=True),
        "top_tags": sorted(tags_count_map.values(), key=lambda x: x["seats_sold"], reverse=True),
    }


def export_group_departures_csv(
    db: Session,
    from_date: date | None = None,
    to_date: date | None = None,
    destination_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> str:
    from_date = from_date or date_from
    to_date = to_date or date_to
    data = get_group_departures_report(db, from_date=from_date, to_date=to_date, destination_id=destination_id)
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow([
        "Departure ID",
        "Tour Package",
        "Destination",
        "Departure City",
        "Start Date",
        "End Date",
        "Capacity",
        "Booked",
        "Available",
        "Fill Rate %",
        "Min Group Size",
        "Revenue (INR)",
        "Waitlist Count",
        "Cancelled Bookings",
        "At Risk (Under Min Group)",
        "Status",
        "Tour Leader",
        "Tags",
    ])

    for row in data["departures"]:
        writer.writerow([
            row["id"],
            row["package_title"],
            row["destination"],
            row["departure_city"],
            row["start_date"],
            row["end_date"],
            row["capacity"],
            row["booked"],
            row["seats_left"],
            row["fill_rate_percent"],
            row["min_group_size"],
            row["revenue_inr"],
            row["waitlist_count"],
            row["cancelled_bookings"],
            "YES" if row["is_at_risk"] else "NO",
            row["status"],
            row["tour_leader_name"],
            ", ".join(row["tags"]),
        ])

    return output.getvalue()
