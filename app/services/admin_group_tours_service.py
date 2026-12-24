"""
Admin CRUD Service for GA1 Group Tours Module:
- Language, DepartureCity, TourTag, BadgeLabel, TourLeader, Departure
- Usage counts & delete protection
- Reorder endpoints
- AuditLog writes on every mutation
"""
from datetime import date, datetime, timedelta
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config.settings import get_settings
from app.exceptions.errors import BadRequestError, ConflictError, NotFoundError
from app.models import (
    AuditLog,
    Booking,
    Departure,
    DepartureCity,
    Language,
    Package,
    RefundRequest,
    SeatHold,
    TourLeader,
    TourTag,
    BadgeLabel,
    User,
    Waitlist,
    departure_tags,
    tour_leader_languages,
)
from app.models.enums import BookingStatus, PackageStatus
from app.schemas.group_tour import (
    AdminDepartureListItem,
    BadgeLabelIn,
    BadgeLabelOut,
    BulkCreateIn,
    BulkCreatePreviewItem,
    DepartureAdminDetail,
    DepartureCityIn,
    DepartureCityOut,
    DepartureIn,
    DepartureOut,
    LanguageIn,
    LanguageOut,
    PassengerItem,
    ReorderIn,
    SeatHoldOut,
    TourLeaderIn,
    TourLeaderOut,
    TourTagIn,
    TourTagOut,
    WaitlistOut,
)
from app.services import pricing_service
from app.services.departure_service import (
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
from app.services.group_tours_cache import invalidate_config_cache


class AdminGroupToursService:
    def __init__(self, db: Session):
        self.db = db
        self.settings = get_settings()

    def _log_audit(
        self,
        entity_type: str,
        entity_id: int,
        action: str,
        user: User | None,
        details: dict,
    ) -> AuditLog:
        log = AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            performed_by_id=user.id if user else None,
            performed_by_email=user.email if user else "system",
            details=details,
        )
        self.db.add(log)
        self.db.flush()
        return log

    # =========================================================================
    # 1. LANGUAGE CRUD & USAGE
    # =========================================================================
    def list_languages(self, active_only: bool = False) -> list[Language]:
        stmt = select(Language)
        if active_only:
            stmt = stmt.where(Language.active.is_(True))
        return list(self.db.scalars(stmt.order_by(Language.sort_order.asc(), Language.id.asc())).all())

    def get_language_usage(self, language_id: int) -> int:
        stmt = select(func.count()).select_from(tour_leader_languages).where(tour_leader_languages.c.language_id == language_id)
        return self.db.scalar(stmt) or 0

    def create_language(self, data: LanguageIn, user: User | None = None) -> Language:
        existing = self.db.scalars(select(Language).where(Language.code == data.code.strip().lower())).first()
        if existing:
            raise ConflictError(f"Language with code '{data.code}' already exists")
        lang = Language(
            code=data.code.strip().lower(),
            name=data.name.strip(),
            native_name=data.native_name.strip(),
            active=data.active,
            sort_order=data.sort_order,
        )
        self.db.add(lang)
        self.db.commit()
        self.db.refresh(lang)
        self._log_audit("language", lang.id, "CREATE", user, {"code": lang.code, "name": lang.name})
        invalidate_config_cache()
        return lang

    def update_language(self, language_id: int, data: LanguageIn, user: User | None = None) -> Language:
        lang = self.db.get(Language, language_id)
        if not lang:
            raise NotFoundError("Language not found")
        lang.code = data.code.strip().lower()
        lang.name = data.name.strip()
        lang.native_name = data.native_name.strip()
        lang.active = data.active
        lang.sort_order = data.sort_order
        self.db.commit()
        self.db.refresh(lang)
        self._log_audit("language", lang.id, "UPDATE", user, {"code": lang.code, "name": lang.name, "active": lang.active})
        invalidate_config_cache()
        return lang

    def delete_language(self, language_id: int, user: User | None = None):
        lang = self.db.get(Language, language_id)
        if not lang:
            raise NotFoundError("Language not found")
        usage = self.get_language_usage(language_id)
        if usage > 0:
            raise BadRequestError(f"Language in use by {usage} tour leader(s). Cannot delete; please deactivate instead.")
        self.db.delete(lang)
        self.db.commit()
        self._log_audit("language", language_id, "DELETE", user, {"code": lang.code, "usage": 0})
        invalidate_config_cache()

    def reorder_languages(self, data: ReorderIn, user: User | None = None):
        for item in data.items:
            lang = self.db.get(Language, item.id)
            if lang:
                lang.sort_order = item.sort_order
        self.db.commit()
        self._log_audit("language", 0, "REORDER", user, {"count": len(data.items)})
        invalidate_config_cache()

    # =========================================================================
    # 2. DEPARTURE CITY CRUD & USAGE
    # =========================================================================
    def list_cities(self, active_only: bool = False) -> list[DepartureCity]:
        stmt = select(DepartureCity)
        if active_only:
            stmt = stmt.where(DepartureCity.active.is_(True))
        return list(self.db.scalars(stmt.order_by(DepartureCity.sort_order.asc(), DepartureCity.id.asc())).all())

    def get_city_usage(self, city_id: int) -> int:
        stmt = select(func.count(Departure.id)).where(Departure.city_id == city_id)
        return self.db.scalar(stmt) or 0

    def create_city(self, data: DepartureCityIn, user: User | None = None) -> DepartureCity:
        existing = self.db.scalars(select(DepartureCity).where(DepartureCity.name == data.name.strip())).first()
        if existing:
            raise ConflictError(f"Departure city '{data.name}' already exists")
        city = DepartureCity(
            name=data.name.strip(),
            state=data.state.strip() if data.state else None,
            code=data.code.strip().upper() if data.code else None,
            active=data.active,
            sort_order=data.sort_order,
        )
        self.db.add(city)
        self.db.commit()
        self.db.refresh(city)
        self._log_audit("departure_city", city.id, "CREATE", user, {"name": city.name})
        invalidate_config_cache()
        return city

    def update_city(self, city_id: int, data: DepartureCityIn, user: User | None = None) -> DepartureCity:
        city = self.db.get(DepartureCity, city_id)
        if not city:
            raise NotFoundError("Departure city not found")
        clean_name = data.name.strip()
        existing = self.db.scalars(
            select(DepartureCity).where(DepartureCity.name == clean_name, DepartureCity.id != city_id)
        ).first()
        if existing:
            raise ConflictError(f"Departure city '{clean_name}' already exists")
        city.name = clean_name
        city.state = data.state.strip() if data.state else None
        city.code = data.code.strip().upper() if data.code else None
        city.active = data.active
        city.sort_order = data.sort_order
        self.db.commit()
        self.db.refresh(city)
        self._log_audit("departure_city", city.id, "UPDATE", user, {"name": city.name, "active": city.active})
        invalidate_config_cache()
        return city

    def delete_city(self, city_id: int, user: User | None = None):
        city = self.db.get(DepartureCity, city_id)
        if not city:
            raise NotFoundError("Departure city not found")
        usage = self.get_city_usage(city_id)
        if usage > 0:
            raise BadRequestError(f"Departure city in use by {usage} departure(s). Cannot delete; please deactivate instead.")
        self.db.delete(city)
        self.db.commit()
        self._log_audit("departure_city", city_id, "DELETE", user, {"name": city.name, "usage": 0})
        invalidate_config_cache()

    def reorder_cities(self, data: ReorderIn, user: User | None = None):
        for item in data.items:
            city = self.db.get(DepartureCity, item.id)
            if city:
                city.sort_order = item.sort_order
        self.db.commit()
        self._log_audit("departure_city", 0, "REORDER", user, {"count": len(data.items)})
        invalidate_config_cache()

    # =========================================================================
    # 3. TOUR TAG CRUD & USAGE
    # =========================================================================
    def list_tags(self, active_only: bool = False) -> list[TourTag]:
        stmt = select(TourTag)
        if active_only:
            stmt = stmt.where(TourTag.active.is_(True))
        return list(self.db.scalars(stmt.order_by(TourTag.sort_order.asc(), TourTag.id.asc())).all())

    def get_tag_usage(self, tag_id: int) -> int:
        stmt = select(func.count()).select_from(departure_tags).where(departure_tags.c.tag_id == tag_id)
        return self.db.scalar(stmt) or 0

    def create_tag(self, data: TourTagIn, user: User | None = None) -> TourTag:
        existing = self.db.scalars(select(TourTag).where(TourTag.slug == data.slug.strip().lower())).first()
        if existing:
            raise ConflictError(f"Tour tag '{data.slug}' already exists")
        clean_slug = data.slug.strip().lower()
        clean_en = str((data.labels or {}).get("en") or clean_slug).strip() or clean_slug
        tag = TourTag(
            slug=clean_slug,
            labels={"en": clean_en},
            colour=data.colour,
            icon=data.icon,
            show_in_filter=data.show_in_filter,
            show_as_badge=data.show_as_badge,
            sort_order=data.sort_order,
            active=data.active,
        )
        self.db.add(tag)
        self.db.commit()
        self.db.refresh(tag)
        self._log_audit("tour_tag", tag.id, "CREATE", user, {"slug": tag.slug})
        invalidate_config_cache()
        return tag

    def update_tag(self, tag_id: int, data: TourTagIn, user: User | None = None) -> TourTag:
        tag = self.db.get(TourTag, tag_id)
        if not tag:
            raise NotFoundError("Tour tag not found")
        clean_slug = data.slug.strip().lower()
        existing = self.db.scalars(
            select(TourTag).where(TourTag.slug == clean_slug, TourTag.id != tag_id)
        ).first()
        if existing:
            raise ConflictError(f"Tour tag '{clean_slug}' already exists")
        clean_en = str((data.labels or {}).get("en") or (tag.labels or {}).get("en") or clean_slug).strip() or clean_slug
        tag.slug = clean_slug
        tag.labels = {"en": clean_en}
        tag.colour = data.colour
        tag.icon = data.icon
        tag.show_in_filter = data.show_in_filter
        tag.show_as_badge = data.show_as_badge
        tag.sort_order = data.sort_order
        tag.active = data.active
        self.db.commit()
        self.db.refresh(tag)
        self._log_audit("tour_tag", tag.id, "UPDATE", user, {"slug": tag.slug, "active": tag.active})
        invalidate_config_cache()
        return tag

    def delete_tag(self, tag_id: int, user: User | None = None):
        tag = self.db.get(TourTag, tag_id)
        if not tag:
            raise NotFoundError("Tour tag not found")
        usage = self.get_tag_usage(tag_id)
        if usage > 0:
            raise BadRequestError(f"Tour tag in use by {usage} departure(s). Cannot delete; please deactivate instead.")
        self.db.delete(tag)
        self.db.commit()
        self._log_audit("tour_tag", tag_id, "DELETE", user, {"slug": tag.slug, "usage": 0})
        invalidate_config_cache()

    def reorder_tags(self, data: ReorderIn, user: User | None = None):
        for item in data.items:
            tag = self.db.get(TourTag, item.id)
            if tag:
                tag.sort_order = item.sort_order
        self.db.commit()
        self._log_audit("tour_tag", 0, "REORDER", user, {"count": len(data.items)})
        invalidate_config_cache()

    # =========================================================================
    # 4. BADGE LABEL CRUD
    # =========================================================================
    def list_badge_labels(self) -> list[BadgeLabel]:
        return list(self.db.scalars(select(BadgeLabel).order_by(BadgeLabel.id.asc())).all())

    def update_badge_label(self, badge_id: int, data: BadgeLabelIn, user: User | None = None) -> BadgeLabel:
        badge = self.db.get(BadgeLabel, badge_id)
        if not badge:
            raise NotFoundError("Badge label not found")
        clean_en = str((data.labels or {}).get("en") or (badge.labels or {}).get("en") or badge.key).strip() or badge.key
        badge.labels = {"en": clean_en}
        badge.colour = data.colour
        badge.enabled = data.enabled
        self.db.commit()
        self.db.refresh(badge)
        self._log_audit("badge_label", badge.id, "UPDATE", user, {"key": badge.key, "enabled": badge.enabled})
        invalidate_config_cache()
        return badge

    # =========================================================================
    # 5. TOUR LEADER CRUD & USAGE
    # =========================================================================
    def list_tour_leaders(self, active_only: bool = False) -> list[TourLeader]:
        stmt = select(TourLeader).options(joinedload(TourLeader.spoken_languages))
        if active_only:
            stmt = stmt.where(TourLeader.active.is_(True))
        return list(self.db.scalars(stmt.order_by(TourLeader.name.asc())).unique())

    def get_leader_usage(self, leader_id: int) -> int:
        stmt = select(func.count(Departure.id)).where(Departure.tour_leader_id == leader_id)
        return self.db.scalar(stmt) or 0

    def create_tour_leader(self, data: TourLeaderIn, user: User | None = None) -> TourLeader:
        # Validate languages: only active languages can be chosen for new leaders
        selected_langs = []
        if data.language_ids:
            for lid in data.language_ids:
                l = self.db.get(Language, lid)
                if not l:
                    raise NotFoundError(f"Language with id {lid} not found")
                if not l.active:
                    raise BadRequestError(f"Language '{l.name}' is deactivated and cannot be chosen for new leaders.")
                selected_langs.append(l)

        # Fallback to language names if IDs not provided
        lang_names = data.languages or [l.name for l in selected_langs]

        leader = TourLeader(
            name=data.name.strip(),
            photo=data.photo,
            phone=data.phone,
            email=data.email,
            bio=data.bio,
            experience_years=data.experience_years,
            rating=data.rating,
            active=data.active,
            languages=lang_names,
        )
        leader.spoken_languages = selected_langs
        self.db.add(leader)
        self.db.commit()
        self.db.refresh(leader)
        self._log_audit("tour_leader", leader.id, "CREATE", user, {"name": leader.name})
        invalidate_config_cache()
        return leader

    def update_tour_leader(self, leader_id: int, data: TourLeaderIn, user: User | None = None) -> TourLeader:
        leader = self.db.get(TourLeader, leader_id)
        if not leader:
            raise NotFoundError("Tour leader not found")

        # Deactivated languages stay on existing leaders if already present; new additions must be active
        existing_lang_ids = {l.id for l in leader.spoken_languages}
        selected_langs = []
        if data.language_ids is not None:
            for lid in data.language_ids:
                l = self.db.get(Language, lid)
                if not l:
                    raise NotFoundError(f"Language with id {lid} not found")
                if lid not in existing_lang_ids and not l.active:
                    raise BadRequestError(f"Language '{l.name}' is deactivated and cannot be newly assigned.")
                selected_langs.append(l)
            leader.spoken_languages = selected_langs

        leader.name = data.name.strip()
        leader.photo = data.photo
        leader.phone = data.phone
        leader.email = data.email
        leader.bio = data.bio
        leader.experience_years = data.experience_years
        leader.rating = data.rating
        leader.active = data.active
        if data.languages:
            leader.languages = data.languages
        elif selected_langs:
            leader.languages = [l.name for l in selected_langs]

        self.db.commit()
        self.db.refresh(leader)
        self._log_audit("tour_leader", leader.id, "UPDATE", user, {"name": leader.name, "active": leader.active})
        invalidate_config_cache()
        return leader

    def delete_tour_leader(self, leader_id: int, user: User | None = None):
        leader = self.db.get(TourLeader, leader_id)
        if not leader:
            raise NotFoundError("Tour leader not found")
        usage = self.get_leader_usage(leader_id)
        if usage > 0:
            raise BadRequestError(f"Tour leader in use by {usage} departure(s). Cannot delete; please deactivate instead.")
        self.db.delete(leader)
        self.db.commit()
        self._log_audit("tour_leader", leader_id, "DELETE", user, {"name": leader.name, "usage": 0})
        invalidate_config_cache()

    # =========================================================================
    # 6. DEPARTURE VALIDATION & PERSISTENCE
    # =========================================================================
    def validate_departure_data(self, package: Package, data: DepartureIn, existing_departure: Departure | None = None) -> tuple[date, date, dict]:
        start_date = data.start_date
        end_date = data.end_date

        # Auto-fill end_date from package duration if empty
        if not end_date:
            duration = package.duration_days or 1
            end_date = start_date + timedelta(days=duration)

        if end_date <= start_date:
            raise BadRequestError("end_date must be strictly after start_date")

        # Capacity rules
        capacity = data.capacity
        if capacity < 1:
            raise BadRequestError("capacity must be at least 1")

        if existing_departure:
            active_holds = get_active_holds_count(self.db, existing_departure.id)
            min_allowed = existing_departure.booked + active_holds
            if capacity < min_allowed:
                raise BadRequestError(f"capacity cannot be dropped below booked + active holds ({min_allowed})")

        # min_group_size <= capacity
        if data.min_group_size > capacity:
            raise BadRequestError("min_group_size cannot exceed capacity")

        # Early bird validations
        effective_price = data.price if data.price is not None else (data.price_override if data.price_override is not None else package.base_price)
        if data.early_bird_price is not None:
            if data.early_bird_price >= effective_price:
                raise BadRequestError("early_bird_price must be strictly less than the standard price")
            if data.early_bird_until is None:
                raise BadRequestError("early_bird_until is required when early_bird_price is set")
            if data.early_bird_until >= start_date:
                raise BadRequestError("early_bird_until must be strictly before start_date")

        # Clean price_by_room: store NULL when not set, never 0
        raw_room = data.price_by_room
        cleaned_room = {}
        if isinstance(raw_room, dict):
            for k in ["twin", "triple", "single_supplement", "child_with_bed", "child_no_bed"]:
                val = raw_room.get(k)
                cleaned_room[k] = val if (val is not None and val > 0) else None
        elif raw_room is not None:
            for k in ["twin", "triple", "single_supplement", "child_with_bed", "child_no_bed"]:
                val = getattr(raw_room, k, None)
                cleaned_room[k] = val if (val is not None and val > 0) else None

        return start_date, end_date, cleaned_room

    def clone_departure(self, departure_id: int, new_start_date: date | None = None, user: User | None = None) -> Departure:
        dep = self.db.get(Departure, departure_id)
        if not dep:
            raise NotFoundError("Departure not found")
        pkg = dep.package
        # Clone with same configuration, custom start_date or start_date + 7 days
        new_start = new_start_date if new_start_date is not None else (dep.start_date + timedelta(days=7))
        duration = (dep.end_date - dep.start_date).days if dep.end_date else (pkg.duration_days or 1)
        new_end = new_start + timedelta(days=duration)

        clone = Departure(
            package_id=dep.package_id,
            start_date=new_start,
            end_date=new_end,
            city_id=dep.city_id,
            departure_city=dep.departure_city,
            capacity=dep.capacity,
            booked=0,
            min_group_size=dep.min_group_size,
            price=dep.price,
            price_override=dep.price_override,
            early_bird_price=dep.early_bird_price,
            early_bird_until=new_start - timedelta(days=7) if dep.early_bird_until else None,
            price_by_room=dep.price_by_room,
            tags=dep.tags or [],
            transport_mode=dep.transport_mode,
            flight_included=dep.flight_included,
            pickup_point=dep.pickup_point,
            pickup_time=dep.pickup_time,
            tour_leader_id=dep.tour_leader_id,
            internal_notes=dep.internal_notes,
            featured=dep.featured,
            hidden=dep.hidden,
            sales_closed=False,
            notes=dep.notes,
            is_active=True,
            status="OPEN",
        )
        clone.tag_objects = list(dep.tag_objects)
        self.db.add(clone)
        self.db.commit()
        self.db.refresh(clone)
        self._log_audit("departure", clone.id, "CLONE", user, {"cloned_from_id": departure_id, "start_date": str(new_start)})
        invalidate_config_cache()
        return clone

    def preview_bulk(self, data: BulkCreateIn) -> list[BulkCreatePreviewItem]:
        pkg = self.db.get(Package, data.package_id)
        if not pkg:
            raise NotFoundError("Package not found")

        y, m = map(int, data.start_month.split("-"))
        cur_date = date(y, m, 1)
        duration = pkg.duration_days or 1
        effective_price = data.price if data.price is not None else (data.price_override if data.price_override is not None else pkg.base_price)

        # City resolution
        city_name = data.departure_city or "Chennai"
        if data.city_id:
            c = self.db.get(DepartureCity, data.city_id)
            if c:
                city_name = c.name

        end_limit = cur_date + timedelta(weeks=data.weeks)

        # Check existing scheduled departure dates to highlight conflicts
        stmt_existing = select(Departure.start_date).where(
            Departure.package_id == pkg.id,
            Departure.start_date >= cur_date,
            Departure.start_date <= end_limit + timedelta(days=duration),
            Departure.status != "CANCELLED",
        )
        existing_dates = set(self.db.scalars(stmt_existing).all())

        items = []
        while cur_date < end_limit:
            if cur_date.weekday() in data.weekdays:
                conflict = cur_date in existing_dates
                items.append(
                    BulkCreatePreviewItem(
                        start_date=cur_date,
                        end_date=cur_date + timedelta(days=duration),
                        departure_city=city_name,
                        city_id=data.city_id,
                        capacity=data.capacity,
                        price=effective_price,
                        selected=not conflict,
                        has_conflict=conflict,
                        conflict_message="Existing departure scheduled on this date" if conflict else None,
                    )
                )
            cur_date += timedelta(days=1)
        return items

    def confirm_bulk(self, data: BulkCreateIn, user: User | None = None) -> list[Departure]:
        pkg = self.db.get(Package, data.package_id)
        if not pkg:
            raise NotFoundError("Package not found")

        preview_items = self.preview_bulk(data)
        dates_to_create = set(data.selected_dates) if data.selected_dates else {p.start_date for p in preview_items if not p.has_conflict}

        city_name = data.departure_city or "Chennai"
        if data.city_id:
            c = self.db.get(DepartureCity, data.city_id)
            if c:
                city_name = c.name

        effective_price = data.price if data.price is not None else (data.price_override if data.price_override is not None else pkg.base_price)

        # Resolve tags
        tag_objs = []
        tag_slugs = data.tags or []
        if data.tag_ids:
            for tid in data.tag_ids:
                t = self.db.get(TourTag, tid)
                if t:
                    tag_objs.append(t)
            tag_slugs = [t.slug for t in tag_objs]

        created = []
        duration = pkg.duration_days or 1
        for p in preview_items:
            if p.start_date in dates_to_create:
                dep = Departure(
                    package_id=pkg.id,
                    start_date=p.start_date,
                    end_date=p.end_date or (p.start_date + timedelta(days=duration)),
                    city_id=data.city_id,
                    departure_city=city_name,
                    capacity=data.capacity,
                    booked=0,
                    min_group_size=data.min_group_size,
                    price=effective_price,
                    price_override=effective_price,
                    price_by_room=data.price_by_room,
                    tags=tag_slugs,
                    tour_leader_id=data.tour_leader_id,
                    internal_notes=data.internal_notes,
                    notes=data.internal_notes,
                    is_active=True,
                    status="OPEN",
                )
                if tag_objs:
                    dep.tag_objects = list(tag_objs)
                self.db.add(dep)
                created.append(dep)

        self.db.commit()
        for dep in created:
            self.db.refresh(dep)
            self._log_audit("departure", dep.id, "BULK_CREATE", user, {
                "package_id": pkg.id,
                "start_date": str(dep.start_date),
                "city": dep.departure_city,
                "price": dep.price,
            })

        invalidate_config_cache()
        return created
