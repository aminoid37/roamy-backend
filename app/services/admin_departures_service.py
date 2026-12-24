"""
Admin Group Departures Service (Phase GT3).
Handles:
- admin listing with counts (capacity, confirmed, held, available, status)
- create, update, duplicate, bulk create
- cancel (requires reason, notifies customers, initiates refund requests)
- close sales, reopen, mark guaranteed override
- hold release
- move traveller to another departure with seat availability re-check
- export passenger list and rooming list CSV
- writes AuditLog for every mutation
"""
import calendar
import csv
from datetime import date, datetime, timedelta, timezone
import io
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config.settings import get_settings
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import (
    AuditLog,
    Booking,
    Departure,
    Destination,
    Package,
    RefundRequest,
    SeatHold,
    TourLeader,
    User,
    Waitlist,
)
from app.models.enums import BookingStatus, PackageStatus
from app.repositories.destination_repository import DestinationRepository
from app.schemas.group_tour import (
    AdminDepartureListItem,
    BulkCreateIn,
    BulkCreatePreviewItem,
    DepartureAdminDetail,
    DepartureAuditLogItem,
    DepartureIn,
    DepartureOut,
    PassengerItem,
    SeatHoldOut,
    TourLeaderOut,
    TourTagOut,
    WaitlistOut,
)
from app.services import pricing_service
from app.services.departure_service import (
    DepartureService,
    compute_available_seats,
    compute_departure_status,
    get_active_holds_count,
    release_expired_holds,
    STATUS_CANCELLED,
    STATUS_CLOSED,
    STATUS_COMPLETED,
    STATUS_GUARANTEED,
    STATUS_OPEN,
    STATUS_SOLD_OUT,
)
from app.services.notification_service import NotificationAdapter


class AdminDeparturesService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()
        self.dest_repo = DestinationRepository(db)

    def _log_audit(
        self,
        departure_id: int,
        action: str,
        user: User | None,
        details: dict,
    ) -> AuditLog:
        log = AuditLog(
            entity_type="departure",
            entity_id=departure_id,
            action=action,
            performed_by_id=user.id if user else None,
            performed_by_email=user.email if user else "system",
            details=details,
        )
        self.db.add(log)
        self.db.flush()
        return log

    def list_admin_departures(
        self,
        package_id: int | None = None,
        search: str | None = None,
        month: str | None = None,  # YYYY-MM
        date_from: date | None = None,
        date_to: date | None = None,
        departure_city: str | None = None,
        city_id: int | None = None,
        status_filter: str | None = None,
        destination_slug: str | None = None,
        tag: str | None = None,
        tour_leader_id: int | None = None,
        featured: bool | None = None,
        hidden: bool | None = None,
        show_past: bool = False,
        sort: str | None = None,
    ) -> list[AdminDepartureListItem]:
        release_expired_holds(self.db)

        today = date.today()

        stmt = (
            select(Departure)
            .join(Package, Departure.package_id == Package.id)
            .options(
                joinedload(Departure.package).joinedload(Package.destination),
                joinedload(Departure.tour_leader),
                joinedload(Departure.city_rel),
                joinedload(Departure.tag_objects),
            )
        )

        if not show_past:
            stmt = stmt.where(Departure.start_date >= today)

        if date_from:
            stmt = stmt.where(Departure.start_date >= date_from)
        if date_to:
            stmt = stmt.where(Departure.start_date <= date_to)

        if package_id:
            stmt = stmt.where(Departure.package_id == package_id)
        if search and search.strip():
            q = f"%{search.strip()}%"
            stmt = stmt.where(or_(Package.title.ilike(q), Package.slug.ilike(q)))
        if city_id:
            stmt = stmt.where(Departure.city_id == city_id)
        elif departure_city:
            stmt = stmt.where(Departure.departure_city.ilike(f"%{departure_city.strip()}%"))
        if month:
            try:
                y, m = map(int, month.split("-"))
                last_d = calendar.monthrange(y, m)[1]
                stmt = stmt.where(Departure.start_date.between(date(y, m, 1), date(y, m, last_d)))
            except ValueError:
                pass
        if destination_slug:
            dest = self.dest_repo.get_by_slug(destination_slug.strip().lower())
            if dest:
                descendant_ids = self.dest_repo.get_descendant_ids(dest.id)
                stmt = stmt.where(Package.destination_id.in_(descendant_ids))
            else:
                return []
        if tour_leader_id:
            stmt = stmt.where(Departure.tour_leader_id == tour_leader_id)
        if featured is not None:
            stmt = stmt.where(Departure.featured.is_(featured))
        if hidden is not None:
            stmt = stmt.where(Departure.hidden.is_(hidden))

        deps = list(self.db.scalars(stmt.order_by(Departure.start_date.asc())).unique())

        from app.models import TourTag
        all_tags_map = {t.slug: t for t in self.db.scalars(select(TourTag)).all() if getattr(t, "slug", None)}

        results = []
        for dep in deps:
            active_holds = get_active_holds_count(self.db, dep.id)
            available = compute_available_seats(dep, active_holds)
            st = compute_departure_status(dep, available, today=today)

            if status_filter and status_filter != "ALL":
                if status_filter == "GUARANTEED":
                    if not (st == STATUS_GUARANTEED or "GUARANTEED" in st):
                        continue
                elif st != status_filter:
                    continue

            tag_slugs = [t.slug for t in dep.tag_objects] if dep.tag_objects else (dep.tags or [])
            if tag and tag.strip():
                if tag.strip() not in tag_slugs:
                    continue

            pkg = dep.package
            price_from, is_early = pricing_service.get_departure_effective_price(dep, pkg, today=today)

            dest_name = pkg.destination.name if pkg.destination else None
            tl_name = dep.tour_leader.name if dep.tour_leader else None
            city_name = dep.city_rel.name if dep.city_rel else dep.departure_city

            tag_objs = []
            if dep.tag_objects:
                tag_objs = [{"id": t.id, "slug": t.slug, "labels": t.labels, "colour": t.colour} for t in dep.tag_objects]
            elif dep.tags:
                for s in dep.tags:
                    t_rec = all_tags_map.get(s)
                    if t_rec:
                        tag_objs.append({"id": t_rec.id, "slug": t_rec.slug, "labels": t_rec.labels, "colour": t_rec.colour})
                    else:
                        tag_objs.append({"id": None, "slug": s, "labels": {"en": s.replace("_", " ").title()}, "colour": "#64748b"})

            results.append(
                AdminDepartureListItem(
                    id=dep.id,
                    package_id=dep.package_id,
                    package_title=pkg.title,
                    package_slug=pkg.slug,
                    package_cover_image=pkg.cover_image or "",
                    destination_name=dest_name,
                    start_date=dep.start_date,
                    end_date=dep.end_date,
                    departure_city=city_name,
                    city_id=dep.city_id,
                    city=city_name,
                    price=dep.price or dep.price_override or (pkg.base_price if pkg else 0),
                    price_from=price_from,
                    early_bird_price=dep.early_bird_price,
                    early_bird_until=dep.early_bird_until,
                    is_early_bird=is_early,
                    capacity=dep.capacity,
                    booked=dep.booked,
                    confirmed=dep.booked,
                    blocked_seats=getattr(dep, "blocked_seats", 0) or 0,
                    held=active_holds,
                    available=available,
                    status=st,
                    tags=tag_slugs,
                    tag_objects=tag_objs,
                    tour_leader_id=dep.tour_leader_id,
                    tour_leader_name=tl_name,
                    featured=bool(dep.featured),
                    hidden=bool(dep.hidden),
                    sales_closed=dep.sales_closed,
                    is_active=dep.is_active,
                )
            )

        if sort == "date_desc":
            results.sort(key=lambda x: x.start_date, reverse=True)
        elif sort == "price_asc":
            results.sort(key=lambda x: x.price_from)
        elif sort == "price_desc":
            results.sort(key=lambda x: x.price_from, reverse=True)
        elif sort == "capacity_asc":
            results.sort(key=lambda x: x.capacity)
        elif sort == "capacity_desc":
            results.sort(key=lambda x: x.capacity, reverse=True)
        elif sort == "status":
            results.sort(key=lambda x: x.status)
        else:
            # Default sort: soonest upcoming departure first
            results.sort(key=lambda x: x.start_date)

        return results

    def quick_edit_departure(
        self,
        departure_id: int,
        price: int | None = None,
        capacity: int | None = None,
        user: User | None = None,
    ) -> AdminDepartureListItem:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")

        active_holds = get_active_holds_count(self.db, dep.id)
        details = {}

        if capacity is not None:
            if capacity < 1:
                raise BadRequestError("Capacity must be at least 1")
            min_required = dep.booked + active_holds
            if capacity < min_required:
                raise BadRequestError(
                    f"Capacity cannot be reduced below committed seats ({dep.booked} booked + {active_holds} held = {min_required})."
                )
            details["old_capacity"] = dep.capacity
            details["new_capacity"] = capacity
            dep.capacity = capacity

        if price is not None:
            if price < 10000:
                raise BadRequestError("Price must be at least ₹100 (10,000 paise)")
            details["old_price"] = dep.price
            details["new_price"] = price
            dep.price = price
            dep.price_override = price

        available = compute_available_seats(dep, active_holds)
        st = compute_departure_status(dep, available, today=date.today())
        dep.status = st

        self.db.commit()
        self.db.refresh(dep)
        self._log_audit(dep.id, "QUICK_EDIT", user, details)

        from app.services.group_tours_cache import invalidate_config_cache
        invalidate_config_cache()

        pkg = dep.package
        price_from, is_early = pricing_service.get_departure_effective_price(dep, pkg, today=date.today())
        city_name = dep.city_rel.name if dep.city_rel else dep.departure_city
        tl_name = dep.tour_leader.name if dep.tour_leader else None
        tag_slugs = [t.slug for t in dep.tag_objects] if dep.tag_objects else (dep.tags or [])
        tag_objs = [{"id": t.id, "slug": t.slug, "labels": t.labels, "colour": t.colour} for t in dep.tag_objects] if dep.tag_objects else []

        return AdminDepartureListItem(
            id=dep.id,
            package_id=dep.package_id,
            package_title=pkg.title,
            package_slug=pkg.slug,
            package_cover_image=pkg.cover_image or "",
            destination_name=pkg.destination.name if pkg.destination else None,
            start_date=dep.start_date,
            end_date=dep.end_date,
            departure_city=city_name,
            city_id=dep.city_id,
            city=city_name,
            price=dep.price or dep.price_override or (pkg.base_price if pkg else 0),
            price_from=price_from,
            early_bird_price=dep.early_bird_price,
            early_bird_until=dep.early_bird_until,
            is_early_bird=is_early,
            capacity=dep.capacity,
            booked=dep.booked,
            confirmed=dep.booked,
            blocked_seats=getattr(dep, "blocked_seats", 0) or 0,
            held=active_holds,
            available=available,
            status=st,
            tags=tag_slugs,
            tag_objects=tag_objs,
            tour_leader_id=dep.tour_leader_id,
            tour_leader_name=tl_name,
            featured=bool(dep.featured),
            hidden=bool(dep.hidden),
            sales_closed=dep.sales_closed,
            is_active=dep.is_active,
        )

    def toggle_hidden(self, departure_id: int, user: User | None = None) -> bool:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")
        dep.hidden = not dep.hidden
        self.db.commit()
        self._log_audit(dep.id, "UPDATE", user, {"hidden": dep.hidden})
        from app.services.group_tours_cache import invalidate_config_cache
        invalidate_config_cache()
        return dep.hidden

    def bulk_action(self, departure_ids: list[int], action: str, user: User | None = None) -> dict:
        deps = self.db.query(Departure).filter(Departure.id.in_(departure_ids)).all()
        today = date.today()
        count = 0
        for dep in deps:
            if action == "close_sales":
                dep.sales_closed = True
                dep.status = "CLOSED"
            elif action == "reopen":
                dep.sales_closed = False
                active_holds = get_active_holds_count(self.db, dep.id)
                available = compute_available_seats(dep, active_holds)
                dep.status = compute_departure_status(dep, available, today=today)
            elif action == "hide":
                dep.hidden = True
            elif action == "show":
                dep.hidden = False
            self._log_audit(dep.id, "BULK_ACTION", user, {"action": action})
            count += 1
        self.db.commit()
        from app.services.group_tours_cache import invalidate_config_cache
        invalidate_config_cache()
        return {"updated": count, "action": action}

    def create_departure(self, data: DepartureIn, package_id: int, user: User | None = None) -> Departure:
        pkg = self.db.get(Package, package_id)
        if not pkg:
            raise NotFoundError(f"Package {package_id} not found")

        # Automatically calculate end_date if omitted
        end_date = data.end_date
        if not end_date and data.start_date:
            end_date = data.start_date + timedelta(days=pkg.duration_days)

        if end_date and end_date <= data.start_date:
            raise BadRequestError("end_date must be strictly after start_date")

        payload = data.model_dump()
        payload["end_date"] = end_date
        payload["package_id"] = package_id

        dep = Departure(**payload)
        self.db.add(dep)
        self.db.commit()
        self.db.refresh(dep)

        self._log_audit(
            departure_id=dep.id,
            action="CREATE",
            user=user,
            details={
                "package_id": package_id,
                "start_date": str(dep.start_date),
                "city": dep.departure_city,
                "capacity": dep.capacity,
                "price_override": dep.price_override,
            },
        )
        self.db.commit()
        return dep

    def update_departure(self, departure_id: int, data: DepartureIn, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError(f"Departure {departure_id} not found")

        svc = DepartureService(self.db)
        svc.validate_departure_update(
            dep,
            new_start_date=data.start_date,
            new_end_date=data.end_date,
            new_capacity=data.capacity,
        )

        old_price = dep.price_override
        old_early_bird = dep.early_bird_price

        for k, v in data.model_dump().items():
            setattr(dep, k, v)

        self.db.commit()
        self.db.refresh(dep)

        action_type = "UPDATE"
        if old_price != dep.price_override or old_early_bird != dep.early_bird_price:
            action_type = "PRICE_CHANGE"

        self._log_audit(
            departure_id=dep.id,
            action=action_type,
            user=user,
            details={
                "capacity": dep.capacity,
                "price_override": dep.price_override,
                "early_bird_price": dep.early_bird_price,
            },
        )
        self.db.commit()
        return dep

    def preview_bulk_create(self, data: BulkCreateIn) -> list[BulkCreatePreviewItem]:
        pkg = self.db.get(Package, data.package_id)
        if not pkg:
            raise NotFoundError(f"Package {data.package_id} not found")

        try:
            y, m = map(int, data.start_month.split("-"))
            curr_date = date(y, m, 1)
        except ValueError:
            raise BadRequestError("Invalid start_month. Use YYYY-MM")

        # Determine cutoff date
        end_boundary = data.end_date or (curr_date + timedelta(weeks=data.weeks))

        preview_items = []
        while curr_date <= end_boundary:
            # Check weekday (0=Monday, 6=Sunday)
            if curr_date.weekday() in data.weekdays:
                end_d = curr_date + timedelta(days=pkg.duration_days)
                price = data.price_override if data.price_override is not None else pkg.base_price
                preview_items.append(
                    BulkCreatePreviewItem(
                        start_date=curr_date,
                        end_date=end_d,
                        departure_city=data.departure_city,
                        capacity=data.capacity,
                        price=price,
                        selected=True,
                    )
                )
            curr_date += timedelta(days=1)

        return preview_items

    def execute_bulk_create(self, data: BulkCreateIn, user: User | None = None) -> list[Departure]:
        previews = self.preview_bulk_create(data)
        selected_dates = set(data.selected_dates) if data.selected_dates else {p.start_date for p in previews}

        pkg = self.db.get(Package, data.package_id)
        created_deps = []

        for p in previews:
            if p.start_date in selected_dates:
                dep = Departure(
                    package_id=data.package_id,
                    start_date=p.start_date,
                    end_date=p.end_date,
                    departure_city=p.departure_city,
                    capacity=data.capacity,
                    min_group_size=data.min_group_size,
                    price_override=data.price_override,
                    price_by_room=data.price_by_room,
                    tags=data.tags,
                    tour_leader_id=data.tour_leader_id,
                    is_active=True,
                    status="OPEN",
                )
                self.db.add(dep)
                created_deps.append(dep)

        self.db.commit()
        for dep in created_deps:
            self.db.refresh(dep)
            self._log_audit(
                departure_id=dep.id,
                action="CREATE",
                user=user,
                details={"bulk": True, "start_date": str(dep.start_date), "city": dep.departure_city},
            )
        self.db.commit()
        return created_deps

    def cancel_departure(self, departure_id: int, reason: str, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")

        dep.status = STATUS_CANCELLED
        dep.is_active = False
        dep.sales_closed = True

        # Fetch all confirmed/paid bookings for this departure
        bookings = (
            self.db.query(Booking)
            .options(joinedload(Booking.payments))
            .filter(
                Booking.departure_id == departure_id,
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID]),
            )
            .all()
        )

        pkg_title = dep.package.title if dep.package else "Tour"
        s_date_str = dep.start_date.strftime("%d %b %Y")

        refund_count = 0
        for b in bookings:
            # Cancel the booking
            b.status = BookingStatus.CANCELLED

            # Calculate total paid amount
            paid_amount = sum(p.amount for p in b.payments if p.status == "VERIFIED") or b.paid_amount

            # Create RefundRequest for paid bookings
            if paid_amount > 0:
                ref_req = RefundRequest(
                    booking_id=b.id,
                    amount=paid_amount,
                    reason=f"Departure cancelled: {reason}",
                    status="PENDING",
                    requested_by_id=user.id if user else None,
                )
                self.db.add(ref_req)
                refund_count += 1

            # Dispatch notification
            cust_email = getattr(b, "customer_email", None) or (b.travellers[0].get("email") if b.travellers else "customer@example.com")
            cust_name = getattr(b, "customer_name", None) or (b.travellers[0].get("name") if b.travellers else "Valued Guest")

            NotificationAdapter.send_departure_cancellation(
                customer_email=cust_email,
                customer_name=cust_name,
                departure_city=dep.departure_city,
                start_date=s_date_str,
                package_title=pkg_title,
                reason=reason,
                refund_amount_paise=paid_amount,
            )

        self._log_audit(
            departure_id=dep.id,
            action="CANCEL",
            user=user,
            details={"reason": reason, "affected_bookings": len(bookings), "refunds_created": refund_count},
        )
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def close_sales(self, departure_id: int, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")
        dep.sales_closed = True
        self._log_audit(departure_id=dep.id, action="CLOSE_SALES", user=user, details={})
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def reopen_sales(self, departure_id: int, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")
        dep.sales_closed = False
        dep.is_active = True
        if dep.status == STATUS_CANCELLED:
            dep.status = STATUS_OPEN
        self._log_audit(departure_id=dep.id, action="REOPEN", user=user, details={})
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def mark_guaranteed(self, departure_id: int, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")
        # Ensure min_group_size is set to or below current booked so it is guaranteed
        dep.min_group_size = min(dep.min_group_size, dep.booked)
        self._log_audit(
            departure_id=dep.id,
            action="MARK_GUARANTEED",
            user=user,
            details={"min_group_size": dep.min_group_size},
        )
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def release_hold(self, hold_id: int, user: User | None = None) -> SeatHold:
        hold = self.db.get(SeatHold, hold_id)
        if not hold:
            raise NotFoundError("Hold not found")
        dep_id = hold.departure_id
        svc = DepartureService(self.db)
        released = svc.release_hold(hold_id)

        self._log_audit(
            departure_id=dep_id,
            action="HOLD_RELEASED",
            user=user,
            details={"hold_id": hold_id, "seats": hold.seats, "session_id": hold.session_id},
        )
        self.db.commit()
        return released

    def move_traveller(
        self,
        booking_id: int,
        target_departure_id: int,
        user: User | None = None,
    ) -> Booking:
        """
        Move all travellers in a booking from one departure to another.
        Re-checks seat availability on target departure using SELECT ... FOR UPDATE.
        """
        booking = self.db.get(Booking, booking_id)
        if not booking:
            raise NotFoundError("Booking not found")

        source_dep_id = booking.departure_id
        if source_dep_id == target_departure_id:
            raise BadRequestError("Target departure is the same as current departure")

        # Lock target departure
        stmt = select(Departure).where(Departure.id == target_departure_id).with_for_update()
        target_dep = self.db.execute(stmt).scalar_one_or_none()
        if not target_dep:
            raise NotFoundError("Target departure not found")

        seats_needed = booking.adults + booking.children
        active_holds = get_active_holds_count(self.db, target_departure_id)
        available = compute_available_seats(target_dep, active_holds)

        if seats_needed > available:
            raise ConflictError(f"Target departure only has {available} seats left (needs {seats_needed})")

        # Decrement from source
        if source_dep_id:
            source_dep = self.db.get(Departure, source_dep_id)
            if source_dep:
                source_dep.booked = max(0, source_dep.booked - seats_needed)

        # Increment target
        target_dep.booked += seats_needed
        booking.departure_id = target_departure_id
        booking.travel_date = target_dep.start_date

        self._log_audit(
            departure_id=target_departure_id,
            action="TRAVELLER_MOVED",
            user=user,
            details={
                "booking_id": booking.id,
                "booking_ref": booking.reference,
                "from_departure_id": source_dep_id,
                "seats": seats_needed,
            },
        )
        self.db.commit()
        self.db.refresh(booking)
        return booking

    def get_departure_admin_detail(self, departure_id: int) -> DepartureAdminDetail:
        release_expired_holds(self.db, departure_id)
        stmt = (
            select(Departure)
            .join(Package, Departure.package_id == Package.id)
            .options(
                joinedload(Departure.package).joinedload(Package.destination),
                joinedload(Departure.tour_leader),
            )
            .where(Departure.id == departure_id)
        )
        dep = self.db.scalar(stmt)
        if not dep:
            raise NotFoundError("Departure not found")

        active_holds = get_active_holds_count(self.db, dep.id)
        available = compute_available_seats(dep, active_holds)
        st = compute_departure_status(dep, available)

        # Bookings & Passengers
        bookings = (
            self.db.query(Booking)
            .options(joinedload(Booking.payments))
            .filter(
                Booking.departure_id == departure_id,
                Booking.status != BookingStatus.CANCELLED,
            )
            .all()
        )

        passengers_list = []
        for b in bookings:
            p_name = b.travellers[0].get("name") if b.travellers else "Guest"
            p_phone = b.travellers[0].get("phone", "") if b.travellers else ""
            p_email = b.travellers[0].get("email", "") if b.travellers else ""
            p_room = b.price_breakdown.get("room_type", "twin") if b.price_breakdown else "twin"

            passengers_list.append(
                PassengerItem(
                    booking_id=b.id,
                    booking_ref=b.reference,
                    customer_name=p_name,
                    phone=p_phone,
                    email=p_email,
                    adults=b.adults,
                    children=b.children,
                    total_seats=b.adults + b.children,
                    room_type=p_room,
                    payment_status=b.status,
                    paid_amount=b.paid_amount,
                    total_amount=b.total_amount,
                    travellers=b.travellers or [],
                    created_at=b.created_at,
                )
            )

        # Holds
        now = datetime.now(timezone.utc)
        holds = (
            self.db.query(SeatHold)
            .filter(
                SeatHold.departure_id == departure_id,
                SeatHold.status == "ACTIVE",
                SeatHold.expires_at > now,
            )
            .all()
        )

        # Waitlist
        waitlists = (
            self.db.query(Waitlist)
            .filter(Waitlist.departure_id == departure_id)
            .order_by(Waitlist.created_at.asc())
            .all()
        )

        # Audit logs
        logs = (
            self.db.query(AuditLog)
            .filter(AuditLog.entity_type == "departure", AuditLog.entity_id == departure_id)
            .order_by(AuditLog.created_at.desc())
            .all()
        )

        dep_out = DepartureOut(
            id=dep.id,
            package_id=dep.package_id,
            start_date=dep.start_date,
            end_date=dep.end_date,
            city_id=dep.city_id,
            departure_city=dep.departure_city,
            capacity=dep.capacity,
            booked=dep.booked,
            blocked_seats=getattr(dep, "blocked_seats", 0) or 0,
            blocked_reason=getattr(dep, "blocked_reason", None),
            seats_left=max(0, dep.capacity - dep.booked - (getattr(dep, "blocked_seats", 0) or 0)),
            available_seats=available,
            active_holds=active_holds,
            min_group_size=dep.min_group_size,
            price=dep.price if dep.price is not None else dep.price_override,
            price_override=dep.price_override,
            early_bird_price=dep.early_bird_price,
            early_bird_until=dep.early_bird_until,
            price_by_room=dep.price_by_room or {},
            tags=dep.tags or [],
            tag_objects=[TourTagOut.model_validate(t) for t in dep.tag_objects] if getattr(dep, "tag_objects", None) else [],
            transport_mode=dep.transport_mode or "flight",
            flight_included=bool(dep.flight_included),
            pickup_point=dep.pickup_point,
            pickup_time=dep.pickup_time,
            tour_leader_id=dep.tour_leader_id,
            tour_leader=TourLeaderOut.model_validate(dep.tour_leader) if dep.tour_leader else None,
            internal_notes=dep.internal_notes,
            featured=bool(dep.featured),
            hidden=bool(dep.hidden),
            sales_closed=dep.sales_closed,
            notes=dep.notes,
            is_active=dep.is_active,
            status=st,
        )

        return DepartureAdminDetail(
            departure=dep_out,
            package_title=dep.package.title,
            package_slug=dep.package.slug,
            destination_name=dep.package.destination.name if dep.package.destination else None,
            passengers=passengers_list,
            holds=[SeatHoldOut.model_validate(h) for h in holds],
            waitlists=[WaitlistOut.model_validate(w) for w in waitlists],
            audit_logs=[
                DepartureAuditLogItem(
                    id=l.id,
                    action=l.action,
                    performed_by_email=l.performed_by_email,
                    details=l.details or {},
                    created_at=l.created_at,
                )
                for l in logs
            ],
        )

    get_admin_departure_detail = get_departure_admin_detail

    def export_passenger_list_csv(self, departure_id: int) -> str:
        detail = self.get_departure_admin_detail(departure_id)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Booking Ref", "Lead Name", "Phone", "Email", "Adults", "Children", "Room Type", "Status", "Paid Amount (INR)"])

        for p in detail.passengers:
            writer.writerow([
                p.booking_ref,
                p.customer_name,
                p.phone,
                p.email,
                p.adults,
                p.children,
                p.room_type,
                p.payment_status,
                f"{(p.paid_amount / 100):.2f}",
            ])
        return output.getvalue()

    def export_passenger_list_pdf(self, departure_id: int) -> bytes:
        detail = self.get_departure_admin_detail(departure_id)
        dep = detail.departure
        title = f"Passenger List - {detail.package_title} ({dep.departure_city})"
        dates = f"{dep.start_date} to {dep.end_date or dep.start_date}"

        lines = [
            f"%PDF-1.4",
            f"% Roamy Vibes Passenger Manifest",
            f"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
            f"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj",
            f"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj",
            f"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj",
        ]

        text_stream = [
            "BT",
            "/F1 16 Tf",
            "50 740 Td",
            f"({title[:60]}) Tj",
            "/F1 10 Tf",
            "0 -20 Td",
            f"(Dates: {dates} | Capacity: {dep.capacity} | Booked: {dep.booked}) Tj",
            "0 -30 Td",
            "/F1 10 Tf",
            "(Ref        Name                 Phone          Room       Status    Seats) Tj",
            "0 -15 Td",
            "(-------------------------------------------------------------------------) Tj",
        ]

        y_offset = -15
        for p in detail.passengers[:35]:
            ref = (p.booking_ref or "")[:10].ljust(10)
            name = (p.customer_name or "Guest")[:18].ljust(20)
            phone = (p.phone or "")[:12].ljust(14)
            room = (p.room_type or "twin")[:8].ljust(10)
            status = (p.payment_status or "")[:8].ljust(10)
            seats = str(p.total_seats)
            row_str = f"({ref} {name} {phone} {room} {status} {seats}) Tj"
            text_stream.extend(["0 -15 Td", row_str])

        text_stream.append("ET")
        stream_content = "\n".join(text_stream)
        stream_len = len(stream_content.encode("latin-1", "replace"))

        lines.append(f"4 0 obj << /Length {stream_len} >>\nstream\n{stream_content}\nendstream\nendobj")
        lines.append("xref\n0 6\n0000000000 65535 f \n0000000040 00000 n \n0000000095 00000 n \n0000000155 00000 n \n0000000450 00000 n \n0000000350 00000 n \n")
        lines.append("trailer << /Size 6 /Root 1 0 R >>\nstartxref\n500\n%%EOF")
        return "\n".join(lines).encode("latin-1", "replace")

    def export_rooming_list_pdf(self, departure_id: int) -> bytes:
        detail = self.get_departure_admin_detail(departure_id)
        dep = detail.departure
        title = f"Rooming Allocation List - {detail.package_title}"
        dates = f"{dep.start_date} to {dep.end_date or dep.start_date}"

        lines = [
            f"%PDF-1.4",
            f"% Roamy Vibes Rooming Manifest",
            f"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
            f"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj",
            f"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj",
            f"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj",
        ]

        text_stream = [
            "BT",
            "/F1 16 Tf",
            "50 740 Td",
            f"({title[:60]}) Tj",
            "/F1 10 Tf",
            "0 -20 Td",
            f"(Dates: {dates} | Departure City: {dep.departure_city}) Tj",
            "0 -30 Td",
            "(Room No    Room Type    Booking Ref   Guest Name) Tj",
            "0 -15 Td",
            "(----------------------------------------------------------------) Tj",
        ]

        room_idx = 1
        for p in detail.passengers[:35]:
            travellers = p.travellers or [{"name": p.customer_name}]
            for t in travellers:
                r_num = f"Room-{room_idx}".ljust(10)
                r_type = (p.room_type or "twin")[:10].ljust(12)
                b_ref = (p.booking_ref or "")[:12].ljust(13)
                g_name = (t.get("name") or "Guest")[:24]
                text_stream.extend(["0 -15 Td", f"({r_num} {r_type} {b_ref} {g_name}) Tj"])
            room_idx += 1

        text_stream.append("ET")
        stream_content = "\n".join(text_stream)
        stream_len = len(stream_content.encode("latin-1", "replace"))

        lines.append(f"4 0 obj << /Length {stream_len} >>\nstream\n{stream_content}\nendstream\nendobj")
        lines.append("xref\n0 6\n0000000000 65535 f \n0000000040 00000 n \n0000000095 00000 n \n0000000155 00000 n \n0000000450 00000 n \n0000000350 00000 n \n")
        lines.append("trailer << /Size 6 /Root 1 0 R >>\nstartxref\n500\n%%EOF")
        return "\n".join(lines).encode("latin-1", "replace")

    def export_rooming_list_csv(self, departure_id: int) -> str:
        detail = self.get_departure_admin_detail(departure_id)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Room No", "Room Type", "Booking Ref", "Guest Name", "Age/Category"])

        room_counter = 1
        for p in detail.passengers:
            travellers = p.travellers or [{"name": p.customer_name, "type": "Adult"}]
            for t in travellers:
                writer.writerow([
                    f"Room-{room_counter}",
                    p.room_type,
                    p.booking_ref,
                    t.get("name", "Guest"),
                    t.get("type", "Adult"),
                ])
            room_counter += 1

        return output.getvalue()

    def add_manual_booking(
        self,
        departure_id: int,
        data,
        user: User | None = None,
    ) -> Booking:
        """
        Add an offline manual booking for a customer.
        Locks departure row with FOR UPDATE and performs atomic seat decrement.
        """
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError("Departure not found")

        active_holds = get_active_holds_count(self.db, departure_id)
        available = compute_available_seats(dep, active_holds)

        if data.seats > available:
            raise ConflictError(
                f"Cannot create manual booking: only {available} seats available (requested {data.seats})."
            )

        # Generate unique reference
        import random, string
        suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
        ref = f"BK-MAN-{suffix}"

        # Find or create offline user
        from app.models import Payment
        from app.models.enums import PaymentStatus
        customer = self.db.query(User).filter(User.phone == data.phone).first() if hasattr(User, "phone") else None
        if not customer and data.email:
            customer = self.db.query(User).filter(User.email == data.email).first()

        booking = Booking(
            reference=ref,
            customer_id=customer.id if customer else None,
            package_id=dep.package_id,
            departure_id=dep.id,
            travel_date=dep.start_date,
            adults=data.seats,
            children=0,
            status=BookingStatus.CONFIRMED,
            total_amount=data.amount_paid,
            paid_amount=data.amount_paid,
            price_breakdown={"room_type": data.room_type, "manual": True, "notes": data.notes},
            travellers=[{"name": data.name, "phone": data.phone, "email": data.email or "", "room_type": data.room_type}],
            notes=f"Manual booking by {user.email if user else 'staff'}: {data.notes or ''}",
        )
        self.db.add(booking)
        self.db.flush()

        # Add payment record
        if data.amount_paid > 0:
            payment = Payment(
                booking_id=booking.id,
                amount=data.amount_paid,
                method=data.payment_mode,
                status=PaymentStatus.VERIFIED,
                reference=f"PAY-MAN-{suffix}",
            )
            self.db.add(payment)

        # Increment booked count atomically
        dep.booked += data.seats

        self._log_audit(
            departure_id=dep.id,
            action="MANUAL_BOOKING",
            user=user,
            details={
                "booking_id": booking.id,
                "booking_ref": ref,
                "seats": data.seats,
                "name": data.name,
                "amount_paid": data.amount_paid,
                "payment_mode": data.payment_mode,
            },
        )
        self.db.commit()
        self.db.refresh(booking)
        return booking

    def block_seats(
        self,
        departure_id: int,
        seats: int,
        reason: str,
        user: User | None = None,
    ) -> Departure:
        """
        Block internal seats with reason, using SELECT ... FOR UPDATE.
        """
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError("Departure not found")

        active_holds = get_active_holds_count(self.db, departure_id)
        available = compute_available_seats(dep, active_holds)

        if seats > available:
            raise ConflictError(
                f"Cannot block {seats} seats: only {available} available."
            )

        dep.blocked_seats = (dep.blocked_seats or 0) + seats
        dep.blocked_reason = reason

        self._log_audit(
            departure_id=dep.id,
            action="SEATS_BLOCKED",
            user=user,
            details={"blocked_seats": dep.blocked_seats, "added": seats, "reason": reason},
        )
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def unblock_seats(
        self,
        departure_id: int,
        seats: int | None = None,
        user: User | None = None,
    ) -> Departure:
        """
        Unblock internal seats, recovering availability. If seats is None, unblocks all.
        """
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError("Departure not found")

        current_blocked = dep.blocked_seats or 0
        if current_blocked <= 0:
            return dep

        unblock_count = min(seats, current_blocked) if seats is not None else current_blocked
        dep.blocked_seats = max(0, current_blocked - unblock_count)
        if dep.blocked_seats == 0:
            dep.blocked_reason = None

        self._log_audit(
            departure_id=dep.id,
            action="SEATS_UNBLOCKED",
            user=user,
            details={"unblocked": unblock_count, "remaining_blocked": dep.blocked_seats},
        )
        self.db.commit()
        self.db.refresh(dep)

        # Trigger waitlist auto-promotion since seats freed up
        try:
            promote_waitlist_for_departure(self.db, dep.id)
        except Exception:
            pass

        return dep

    def change_capacity(
        self,
        departure_id: int,
        new_capacity: int,
        user: User | None = None,
    ) -> Departure:
        """
        Change departure capacity. Cannot drop below booked + held + blocked.
        """
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError("Departure not found")

        active_holds = get_active_holds_count(self.db, departure_id)
        blocked = dep.blocked_seats or 0
        min_allowed = dep.booked + active_holds + blocked

        if new_capacity < min_allowed:
            raise ConflictError(
                f"Capacity cannot be reduced to {new_capacity}. Minimum allowed is {min_allowed} (Booked: {dep.booked}, Held: {active_holds}, Blocked: {blocked})."
            )

        old_cap = dep.capacity
        dep.capacity = new_capacity

        self._log_audit(
            departure_id=dep.id,
            action="CAPACITY_CHANGED",
            user=user,
            details={"old_capacity": old_cap, "new_capacity": new_capacity},
        )
        self.db.commit()
        self.db.refresh(dep)
        return dep

    def notify_waitlist_next(self, departure_id: int, user: User | None = None) -> Waitlist | None:
        """Manually trigger promotion of the next waiting person."""
        promoted = promote_waitlist_for_departure(self.db, departure_id)
        if promoted:
            self._log_audit(
                departure_id=departure_id,
                action="WAITLIST_NOTIFIED",
                user=user,
                details={"waitlist_id": promoted.id, "name": promoted.name, "seats": promoted.seats},
            )
            self.db.commit()
        return promoted

    def offer_seat_to_waitlist(
        self,
        departure_id: int,
        waitlist_id: int,
        hold_hours: int = 24,
        user: User | None = None,
    ) -> SeatHold:
        """
        Admin offers a seat directly to a waitlisted customer, creating an active hold.
        """
        stmt = select(Departure).where(Departure.id == departure_id).with_for_update()
        dep = self.db.execute(stmt).scalar_one_or_none()
        if not dep:
            raise NotFoundError("Departure not found")

        wl = self.db.get(Waitlist, waitlist_id)
        if not wl or wl.departure_id != departure_id:
            raise NotFoundError("Waitlist entry not found")

        active_holds = get_active_holds_count(self.db, departure_id)
        available = compute_available_seats(dep, active_holds)

        if wl.seats > available:
            raise ConflictError(f"Cannot offer seat: only {available} available (needs {wl.seats}).")

        now = datetime.now(timezone.utc)
        import uuid
        hold = SeatHold(
            departure_id=departure_id,
            user_id=wl.user_id,
            session_id=f"wl_offer_{wl.id}_{uuid.uuid4().hex[:8]}",
            seats=wl.seats,
            expires_at=now + timedelta(hours=hold_hours),
            status="ACTIVE",
        )
        self.db.add(hold)

        wl.status = "NOTIFIED"
        wl.notified_at = now
        wl.priority_expires_at = hold.expires_at

        self._log_audit(
            departure_id=departure_id,
            action="WAITLIST_SEAT_OFFERED",
            user=user,
            details={"waitlist_id": wl.id, "hold_id": hold.id, "seats": wl.seats, "hours": hold_hours},
        )
        self.db.commit()
        self.db.refresh(hold)

        # Notify customer
        from app.services.notification_service import NotificationAdapter
        NotificationAdapter.send_email(
            wl.email,
            "Seat Offer for your Tour!",
            f"Dear {wl.name}, a seat has been reserved for you for {hold_hours} hours. Please complete your reservation online."
        )
        return hold

    def remove_waitlist_entry(
        self,
        departure_id: int,
        waitlist_id: int,
        user: User | None = None,
    ) -> None:
        wl = self.db.get(Waitlist, waitlist_id)
        if not wl or wl.departure_id != departure_id:
            raise NotFoundError("Waitlist entry not found")

        wl.status = "CANCELLED"
        self._log_audit(
            departure_id=departure_id,
            action="WAITLIST_REMOVED",
            user=user,
            details={"waitlist_id": wl.id, "name": wl.name},
        )
        self.db.commit()
