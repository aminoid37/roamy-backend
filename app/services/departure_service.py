"""Group tour departure seat math, hold lifecycle, and status resolution engine."""
import threading
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

_hold_lock = threading.Lock()

from app.config.settings import get_settings
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import Booking, Departure, Package, SeatHold, TourLeader, Waitlist


# Status enum constants
STATUS_CANCELLED = "CANCELLED"
STATUS_COMPLETED = "COMPLETED"
STATUS_CLOSED = "CLOSED"
STATUS_SOLD_OUT = "SOLD_OUT"
STATUS_FEW_SEATS = "FEW_SEATS"
STATUS_GUARANTEED = "GUARANTEED"
STATUS_GUARANTEED_FEW_SEATS = "GUARANTEED_FEW_SEATS"
STATUS_OPEN = "OPEN"


def release_expired_holds(db: Session, departure_id: int | None = None) -> int:
    """
    Safely expire seat holds past their expires_at date/time.
    Can be run as a cron or lazily before every availability read.
    Seats from expired holds immediately return to the available pool.
    """
    now = datetime.now(timezone.utc)
    stmt = (
        select(SeatHold)
        .where(
            SeatHold.status == "ACTIVE",
            SeatHold.expires_at <= now,
        )
    )
    if departure_id:
        stmt = stmt.where(SeatHold.departure_id == departure_id)

    expired_holds = db.scalars(stmt).all()
    count = len(expired_holds)
    affected_dep_ids = set()
    for hold in expired_holds:
        hold.status = "EXPIRED"
        affected_dep_ids.add(hold.departure_id)
    if count > 0:
        db.commit()
        for dep_id in affected_dep_ids:
            try:
                promote_waitlist_for_departure(db, dep_id)
            except Exception:
                pass
    return count


def promote_waitlist_for_departure(db: Session, departure_id: int) -> Waitlist | None:
    """
    When seats free up (hold expiry, hold release, booking cancellation),
    checks if a waiting customer can be promoted with a 12-hour priority window.
    """
    dep = db.get(Departure, departure_id)
    if not dep or not getattr(dep, "is_active", True) or getattr(dep, "status", None) == STATUS_CANCELLED:
        return None

    active_holds = get_active_holds_count(db, departure_id)
    avail = compute_available_seats(dep, active_holds)
    if avail <= 0:
        return None

    now = datetime.now(timezone.utc)

    # Expire any previously notified person whose 12-hour priority expired
    expired_notified = db.scalars(
        select(Waitlist).where(
            Waitlist.departure_id == departure_id,
            Waitlist.status == "NOTIFIED",
            Waitlist.priority_expires_at <= now,
        )
    ).all()
    for w in expired_notified:
        w.status = "EXPIRED"

    # Find earliest WAITING person in FIFO order whose seats fit in avail
    waiting = db.scalars(
        select(Waitlist)
        .where(
            Waitlist.departure_id == departure_id,
            Waitlist.status == "WAITING",
            Waitlist.seats <= avail,
        )
        .order_by(Waitlist.created_at.asc())
    ).first()

    if waiting:
        waiting.status = "NOTIFIED"
        waiting.notified_at = now
        waiting.priority_expires_at = now + timedelta(hours=12)
        db.commit()

        # Send priority link via NotificationAdapter
        from app.services.notification_service import NotificationAdapter
        priority_url = f"/group-tours?departure={departure_id}&priority_token=wl_{waiting.id}"
        NotificationAdapter.send_email(
            waiting.email,
            "Good news! Seats opened up for your tour",
            f"Dear {waiting.name}, {waiting.seats} seat(s) are now open for departure on {dep.start_date}. Claim your seats within 12 hours: {priority_url}"
        )
        NotificationAdapter.send_sms(
            waiting.mobile,
            f"Roamy Vibes: Seats opened for your tour on {dep.start_date}! Book within 12 hours: {priority_url}"
        )
        return waiting

    db.commit()
    return None


def notify_matching_requests(db: Session, departure: Departure) -> int:
    """
    Job-safe function: When a departure is published or created,
    notifies matching NotifyRequest users and creates a Lead with source NOTIFY_ME.
    """
    from app.models import NotifyRequest, Lead
    from app.services.notification_service import NotificationAdapter

    pkg = departure.package
    month_str = departure.start_date.strftime("%Y-%m")

    # Match by package_id or destination_id
    stmt = select(NotifyRequest).where(
        (NotifyRequest.package_id == departure.package_id) |
        (NotifyRequest.destination_id == (pkg.destination_id if pkg else None))
    )
    requests = db.scalars(stmt).all()
    notified_count = 0

    for req in requests:
        # Check month if specified
        if req.month and req.month != month_str:
            continue

        pkg_title = pkg.title if pkg else "your selected tour"
        dep_url = f"/packages/{pkg.slug if pkg else ''}?departure={departure.id}"
        NotificationAdapter.send_email(
            req.email,
            f"New Departure Published: {pkg_title}",
            f"A new departure for {pkg_title} has been scheduled for {departure.start_date} from {departure.departure_city}. Book now: {dep_url}"
        )
        NotificationAdapter.send_sms(
            req.mobile,
            f"Roamy Vibes: New departure open for {pkg_title} on {departure.start_date} from {departure.departure_city}!"
        )

        lead = Lead(
            name=f"Notify: {req.mobile}",
            mobile=req.mobile,
            email=req.email,
            destination=pkg.destination.name if pkg and pkg.destination else None,
            source="NOTIFY_ME",
            message=f"Interested in departure starting {departure.start_date}",
        )
        db.add(lead)
        notified_count += 1

    if notified_count > 0:
        db.commit()
    return notified_count


def get_active_holds_count(db: Session, departure_id: int) -> int:
    """Count seats locked under ACTIVE and non-expired holds."""
    now = datetime.now(timezone.utc)
    res = db.execute(
        select(func.coalesce(func.sum(SeatHold.seats), 0))
        .where(
            SeatHold.departure_id == departure_id,
            SeatHold.status == "ACTIVE",
            SeatHold.expires_at > now,
        )
    ).scalar_one()
    return int(res)


def compute_available_seats(departure: Departure, active_holds: int) -> int:
    """
    available = capacity - booked - blocked_seats - active_holds
    One seat = 1 adult or 1 child. Infants (age < 2) do not consume a seat.
    """
    blocked = getattr(departure, "blocked_seats", 0) or 0
    avail = departure.capacity - departure.booked - blocked - active_holds
    return max(0, avail)


def compute_departure_status(
    departure: Departure,
    available_seats: int,
    sales_cutoff_days: int | None = None,
    today: date | None = None,
) -> str:
    """
    Status is computed dynamically, never trusted from the client:
    1. CANCELLED: if departure status is explicitly set to CANCELLED or not active.
    2. COMPLETED: end_date passed (or start_date passed if end_date not set).
    3. CLOSED: sales_closed is True or start_date <= today + sales_cutoff_days.
    4. SOLD_OUT: available_seats == 0.
    5. FEW_SEATS: available <= 5 or available <= 0.20 * capacity.
    6. GUARANTEED: booked >= min_group_size. (If also FEW_SEATS, both attributes apply; primary status GUARANTEED_FEW_SEATS or GUARANTEED).
    7. OPEN: default open status.
    """
    if getattr(departure, "status", None) == STATUS_CANCELLED or getattr(departure, "is_active", True) is False:
        return STATUS_CANCELLED

    if today is None:
        today = date.today()

    if sales_cutoff_days is None:
        sales_cutoff_days = get_settings().sales_cutoff_days

    # 2. COMPLETED
    effective_end = departure.end_date or departure.start_date
    if effective_end < today:
        return STATUS_COMPLETED

    # 3. CLOSED
    cutoff_date = today + timedelta(days=sales_cutoff_days)
    if departure.sales_closed or departure.start_date <= cutoff_date:
        return STATUS_CLOSED

    # 4. SOLD OUT
    if available_seats <= 0:
        return STATUS_SOLD_OUT

    # 5 & 6. FEW SEATS & GUARANTEED
    capacity = departure.capacity or 30
    booked = departure.booked or 0
    min_group = departure.min_group_size or 15
    is_few_seats = available_seats <= 5 or (available_seats <= 0.20 * capacity)
    is_guaranteed = booked >= min_group

    if is_guaranteed and is_few_seats:
        return STATUS_GUARANTEED_FEW_SEATS
    if is_guaranteed:
        return STATUS_GUARANTEED
    if is_few_seats:
        return STATUS_FEW_SEATS

    return STATUS_OPEN


class DepartureService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    def get_departure_with_stats(self, departure_id: int) -> tuple[Departure, int, int, str]:
        """
        Lazily releases expired holds and returns (departure, active_holds, available_seats, status).
        """
        release_expired_holds(self.db, departure_id)
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError(f"Departure with ID {departure_id} not found")

        active_holds = get_active_holds_count(self.db, departure_id)
        avail = compute_available_seats(dep, active_holds)
        status_val = compute_departure_status(dep, avail, self.settings.sales_cutoff_days)
        return dep, active_holds, avail, status_val

    def create_hold(
        self,
        departure_id: int,
        seats: int,
        session_id: str,
        user_id: int | None = None,
        custom_hours: int | None = None,
    ) -> SeatHold:
        """
        Creates a seat hold inside a transaction using SELECT ... FOR UPDATE on the departure row
        to prevent race conditions / double bookings on remaining seats.
        """
        if seats <= 0:
            raise BadRequestError("Seats requested must be at least 1")

        max_seats = getattr(self.settings, "max_seats_per_hold", 9)
        if seats > max_seats:
            raise BadRequestError(f"Maximum {max_seats} seats allowed per hold")

        # Expire any old holds lazily first
        release_expired_holds(self.db, departure_id)

        with _hold_lock:
            # Concurrency safety: SELECT ... FOR UPDATE
            stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
            dep = self.db.execute(stmt).scalar_one_or_none()
            if not dep:
                raise NotFoundError(f"Departure {departure_id} not found")

            # One active hold per user or session per departure: release prior active holds
            from sqlalchemy import or_
            prior_conds = [SeatHold.departure_id == departure_id, SeatHold.status == "ACTIVE"]
            if user_id:
                prior_conds.append(or_(SeatHold.user_id == user_id, SeatHold.session_id == session_id))
            else:
                prior_conds.append(SeatHold.session_id == session_id)

            prior_holds = self.db.execute(select(SeatHold).where(*prior_conds)).scalars().all()
            for ph in prior_holds:
                ph.status = "RELEASED"
            if prior_holds:
                self.db.flush()

            active_holds = get_active_holds_count(self.db, departure_id)
            available = compute_available_seats(dep, active_holds)

            if seats > available:
                raise ConflictError(f"Only {available} seats left")

            hours = custom_hours if custom_hours is not None else self.settings.hold_hours
            now = datetime.now(timezone.utc)
            expires_at = now + timedelta(hours=hours)

            hold = SeatHold(
                departure_id=departure_id,
                user_id=user_id,
                session_id=session_id,
                seats=seats,
                expires_at=expires_at,
                status="ACTIVE",
                extended_count=0,
            )
            self.db.add(hold)
            self.db.flush()
            self.db.commit()
            self.db.refresh(hold)
            return hold

    def join_waitlist(
        self,
        departure_id: int,
        name: str,
        mobile: str,
        email: str,
        seats: int = 1,
        user_id: int | None = None,
    ) -> Waitlist:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError(f"Departure {departure_id} not found")

        lead = Lead(
            name=name,
            mobile=mobile,
            email=email,
            destination=dep.package.title if dep.package else "Group Tour",
            people_count=seats,
            travel_date=str(dep.start_date),
            source="WAITLIST",
            status="NEW",
            message=f"Joined waitlist for {dep.package.title if dep.package else 'Tour'} departing {dep.start_date} from {dep.departure_city} ({seats} seats)",
        )
        self.db.add(lead)
        self.db.flush()

        w = Waitlist(
            departure_id=departure_id,
            name=name,
            mobile=mobile,
            email=email,
            seats=seats,
            user_id=user_id,
            status="WAITING",
            lead_id=lead.id,
        )
        self.db.add(w)
        self.db.commit()
        self.db.refresh(w)
        return w

    def extend_hold(self, hold_id: int, additional_hours: int | None = None) -> SeatHold:
        """
        Extend a hold once by additional hours (default hold_hours).
        """
        hold = self.db.get(SeatHold, hold_id)
        if not hold:
            raise NotFoundError("Hold not found")
        if hold.status != "ACTIVE":
            raise BadRequestError(f"Cannot extend hold in status '{hold.status}'")
        if hold.extended_count >= 1:
            raise BadRequestError("Seat hold can only be extended once")

        hours = additional_hours if additional_hours is not None else self.settings.hold_hours
        hold.expires_at = hold.expires_at + timedelta(hours=hours)
        hold.extended_count += 1
        self.db.commit()
        self.db.refresh(hold)
        return hold

    def release_hold(self, hold_id: int) -> SeatHold:
        """Explicitly release a hold so seats return immediately to the pool."""
        hold = self.db.get(SeatHold, hold_id)
        if not hold:
            raise NotFoundError("Hold not found")
        if hold.status == "ACTIVE":
            hold.status = "RELEASED"
            self.db.commit()
            self.db.refresh(hold)
            try:
                promote_waitlist_for_departure(self.db, hold.departure_id)
            except Exception:
                pass
        return hold

    def convert_hold_to_booking(
        self,
        departure_id: int,
        seats: int,
        customer_id: int,
        package_id: int,
        hold_id: int | None = None,
        travel_date: date | None = None,
        adults: int = 1,
        children: int = 0,
        total_amount: int = 0,
        price_breakdown: dict | None = None,
        travellers: list | None = None,
    ) -> Booking:
        """
        Atomically confirm booking and increment booked seats using SELECT ... FOR UPDATE.
        If a hold_id was provided, mark the hold as CONVERTED.
        """
        # Lock departure row
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError(f"Departure {departure_id} not found")

        # If a hold is being converted
        if hold_id:
            hold = self.db.get(SeatHold, hold_id)
            if not hold or hold.departure_id != departure_id:
                raise BadRequestError("Invalid seat hold for this departure")
            if hold.status != "ACTIVE":
                raise BadRequestError(f"Seat hold is '{hold.status}', cannot convert")
            if hold.expires_at <= datetime.now(timezone.utc):
                hold.status = "EXPIRED"
                self.db.commit()
                raise BadRequestError("Seat hold has expired")
            # Mark hold converted
            hold.status = "CONVERTED"
        else:
            # Direct booking without prior hold: check availability
            active_holds = get_active_holds_count(self.db, departure_id)
            avail = compute_available_seats(dep, active_holds)
            if seats > avail:
                raise ConflictError(f"Only {avail} seats left")

        # Increment booked count on departure
        dep.booked += seats

        import uuid
        booking = Booking(
            reference=f"BK-{uuid.uuid4().hex[:8].upper()}",
            customer_id=customer_id,
            package_id=package_id,
            departure_id=departure_id,
            travel_date=travel_date or dep.start_date,
            adults=adults,
            children=children,
            total_amount=total_amount,
            paid_amount=0,
            price_breakdown=price_breakdown or {},
            travellers=travellers or [],
            status="CONFIRMED",
        )
        self.db.add(booking)
        self.db.commit()
        self.db.refresh(booking)
        return booking

    def validate_departure_update(
        self,
        dep: Departure,
        new_start_date: date | None = None,
        new_end_date: date | None = None,
        new_capacity: int | None = None,
    ) -> None:
        """
        Validation:
        - end_date after start_date
        - capacity >= booked + holds when lowering
        """
        s_date = new_start_date or dep.start_date
        e_date = new_end_date or dep.end_date
        if s_date and e_date and e_date <= s_date:
            raise BadRequestError("end_date must be strictly after start_date")

        if new_capacity is not None:
            active_holds = get_active_holds_count(self.db, dep.id)
            required_min = dep.booked + active_holds
            if new_capacity < required_min:
                raise BadRequestError(
                    f"Cannot lower capacity to {new_capacity}: already {dep.booked} booked and {active_holds} active hold(s) (minimum {required_min})"
                )

    def validate_departure_deletion(self, dep: Departure) -> None:
        """
        Validation:
        - cannot delete a departure that has bookings (cancel instead)
        """
        booking_count = self.db.execute(
            select(func.count(Booking.id)).where(Booking.departure_id == dep.id)
        ).scalar_one()

        if booking_count > 0 or dep.booked > 0:
            raise BadRequestError(
                f"Cannot delete departure with ID {dep.id} because it has {booking_count} booking(s). Cancel the departure instead."
            )
