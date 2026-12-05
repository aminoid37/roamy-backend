from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.exceptions.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models import Booking, Payment, User, SeatHold
from app.models.enums import BookingStatus, PackageStatus
from app.repositories.booking_repository import BookingRepository
from app.repositories.package_repository import PackageRepository
from app.schemas.booking import BookingIn, PaymentIn
from app.services import pricing_service
from app.services.departure_service import (
    compute_available_seats,
    get_active_holds_count,
    promote_waitlist_for_departure,
)
from app.utils.helpers import booking_reference
from app.utils.permissions import has_permission


class BookingService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = BookingRepository(db)
        self.packages = PackageRepository(db)

    def create(self, customer: User, data: BookingIn) -> Booking:
        pkg = self.packages.get(data.package_id)
        if not pkg or pkg.status != PackageStatus.PUBLISHED:
            raise NotFoundError("Package not available")
        dep = None
        seats = data.adults + data.children
        if data.departure_id:
            dep = self.packages.get_departure(data.departure_id)
            if not dep or dep.package_id != pkg.id:
                raise NotFoundError("Departure not found")

            if data.hold_id:
                hold = self.db.get(SeatHold, data.hold_id)
                if not hold or hold.departure_id != dep.id:
                    raise BadRequestError("Invalid seat hold for this departure")
                if hold.status != "ACTIVE":
                    raise BadRequestError(f"Seat hold is '{hold.status}', cannot convert")
                hold_exp = hold.expires_at if hold.expires_at.tzinfo else hold.expires_at.replace(tzinfo=timezone.utc)
                if hold_exp <= datetime.now(timezone.utc):
                    hold.status = "EXPIRED"
                    self.db.commit()
                    promote_waitlist_for_departure(self.db, dep.id)
                    raise BadRequestError("Your hold has expired. Please hold again.")
                # Convert hold
                hold.status = "CONVERTED"
                hold.user_id = customer.id
            else:
                active_holds = get_active_holds_count(self.db, dep.id)
                avail = compute_available_seats(dep, active_holds)
                if seats > avail:
                    raise ConflictError(f"Only {avail} seats left on this departure")
            dep.booked += seats

        breakdown = pricing_service.quote(
            package=pkg,
            adults=data.adults,
            children=data.children,
            departure=dep,
            room_type=data.room_type,
            children_with_bed=data.children_with_bed,
            children_no_bed=data.children_no_bed,
            single_rooms=data.single_rooms,
        )
        breakdown["payment_plan"] = data.payment_plan

        booking = Booking(
            reference=booking_reference(),
            customer_id=customer.id,
            package_id=pkg.id,
            departure_id=dep.id if dep else None,
            travel_date=dep.start_date if dep else data.travel_date,
            adults=data.adults,
            children=data.children,
            total_amount=breakdown["total"],
            price_breakdown=breakdown,
            travellers=data.travellers,
        )
        return self.repo.add(booking)

    def get_for(self, user: User, booking_id: int) -> Booking:
        b = self.repo.get(booking_id)
        if not b:
            raise NotFoundError("Booking not found")
        if b.customer_id != user.id and not has_permission(user.role, "booking.view"):
            raise ForbiddenError()
        return b

    def pay(self, user: User, booking_id: int, data: PaymentIn) -> Booking:
        """MOCK payment. Replace with the real gateway adapter + webhook later."""
        b = self.get_for(user, booking_id)
        if b.status == BookingStatus.CANCELLED:
            raise ConflictError("Booking is cancelled")
        due = b.total_amount - b.paid_amount
        amount = data.amount or (b.price_breakdown.get("advance", due) if b.paid_amount == 0 else due)
        amount = min(amount, due)
        if amount <= 0:
            raise ConflictError("Nothing to pay")
        b.payments.append(Payment(amount=amount, method=data.method, reference=f"MOCK-{b.reference}-{len(b.payments)+1}"))
        b.paid_amount += amount
        b.status = BookingStatus.CONFIRMED if b.paid_amount >= b.total_amount else BookingStatus.PARTIALLY_PAID
        return self.repo.save(b)

    def cancel(self, user: User, booking_id: int, reason: str = "") -> Booking:
        """Cancel a booking, release booked seats on departure, and promote waitlist."""
        b = self.get_for(user, booking_id)
        if b.status == BookingStatus.CANCELLED:
            raise ConflictError("Booking is already cancelled")

        b.status = BookingStatus.CANCELLED
        if reason:
            b.price_breakdown["cancellation_reason"] = reason

        if b.departure_id:
            dep = self.packages.get_departure(b.departure_id)
            if dep:
                seats = b.adults + b.children
                dep.booked = max(0, dep.booked - seats)
                self.db.flush()
                try:
                    promote_waitlist_for_departure(self.db, dep.id)
                except Exception:
                    pass

        return self.repo.save(b)
