"""
Public departures query, filtering, caching, facets and calendar service (Phase GT2 & GA1).
"""
import calendar
from datetime import date, datetime, timedelta
import math
import time
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config.settings import get_settings
from app.exceptions.errors import NotFoundError
from app.models import (
    BadgeLabel,
    Departure,
    DepartureCity,
    Destination,
    Language,
    Package,
    TourLeader,
    TourTag,
    tour_leader_languages,
)
from app.models.enums import PackageStatus
from app.repositories.destination_repository import DestinationRepository
from app.schemas.group_tour import (
    CalendarDayItem,
    DepartureDetailOut,
    DeparturesCalendarResponse,
    DeparturesFacets,
    DestinationFacet,
    FacetCount,
    MonthFacet,
    NextDepartureSummary,
    PackageChip,
    PublicDepartureItem,
    PublicDeparturesResponse,
    TourLeaderOut,
    TourLeaderSummary,
)
from app.services import pricing_service
from app.services.departure_service import (
    DepartureService,
    compute_available_seats,
    compute_departure_status,
    get_active_holds_count,
    release_expired_holds,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_GUARANTEED,
    STATUS_GUARANTEED_FEW_SEATS,
)

# 60-second in-memory facet cache
_facets_cache: dict[str, tuple[float, DeparturesFacets]] = {}
FACET_CACHE_TTL = 60.0  # seconds


class PublicDeparturesService:
    def __init__(self, db: Session):
        self.db = db
        self.dest_repo = DestinationRepository(db)
        self.settings = get_settings()

    def _get_active_future_departures_query(self, today: date | None = None, preview: bool = False):
        """
        Base query: ONLY published packages, active non-cancelled, non-hidden future departures.
        If preview is True (staff only), also includes hidden and inactive departures.
        """
        if today is None:
            today = date.today()

        stmt = (
            select(Departure)
            .join(Package, Departure.package_id == Package.id)
            .options(
                joinedload(Departure.package).joinedload(Package.destination),
                joinedload(Departure.tour_leader).joinedload(TourLeader.spoken_languages),
                joinedload(Departure.city_rel),
                joinedload(Departure.tag_objects),
            )
        )
        if preview:
            return stmt.where(
                Departure.status != STATUS_CANCELLED,
                Departure.start_date >= today,
            )
        else:
            return stmt.where(
                Package.status == PackageStatus.PUBLISHED,
                Departure.is_active.is_(True),
                Departure.hidden.is_(False),
                Departure.status != STATUS_CANCELLED,
                Departure.start_date >= today,
            )

    def list_public_departures(
        self,
        month: str | None = None,  # YYYY-MM
        date_from: date | None = None,
        date_to: date | None = None,
        departure_city: str | None = None,
        destination_slug: str | None = None,
        package_id: int | None = None,
        category: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        days: int | None = None,
        tags: list[str] | None = None,
        guaranteed_only: bool = False,
        available_only: bool = False,
        leader_language: str | None = None,
        sort: str = "date",  # date, price_asc, price_desc, seats_left, popularity
        page: int = 1,
        page_size: int = 12,
        lang: str = "en",
        today: date | None = None,
        preview: bool = False,
    ) -> PublicDeparturesResponse:
        """
        Query public departures with all filtering, rollups, sorting, and pagination.
        """
        if today is None:
            today = date.today()

        # Lazy release of expired holds
        release_expired_holds(self.db)

        stmt = self._get_active_future_departures_query(today=today, preview=preview)

        # 1. Month filter (YYYY-MM)
        if month:
            try:
                y, m = map(int, month.split("-"))
                last_day = calendar.monthrange(y, m)[1]
                m_start = date(y, m, 1)
                m_end = date(y, m, last_day)
                stmt = stmt.where(Departure.start_date.between(m_start, m_end))
            except ValueError:
                pass

        # 2. Date range
        if date_from:
            stmt = stmt.where(Departure.start_date >= date_from)
        if date_to:
            stmt = stmt.where(Departure.start_date <= date_to)

        # 3. Departure City
        if departure_city:
            stmt = stmt.where(Departure.departure_city.ilike(f"%{departure_city.strip()}%"))

        # 4. Destination Roll-up (include destination + ALL descendants in the tree)
        if destination_slug:
            dest = self.dest_repo.get_by_slug(destination_slug.strip().lower())
            if dest:
                descendant_ids = self.dest_repo.get_descendant_ids(dest.id)
                stmt = stmt.where(Package.destination_id.in_(descendant_ids))
            else:
                return PublicDeparturesResponse(items=[], total=0, page=page, page_size=page_size, total_pages=0)

        # 5. Package ID
        if package_id:
            stmt = stmt.where(Departure.package_id == package_id)

        # 6. Category
        if category:
            stmt = stmt.where(Package.category == category.strip().lower())

        # 7. Days / Duration
        if days:
            stmt = stmt.where(Package.duration_days == days)

        # Fetch candidate departures
        all_candidates = list(self.db.scalars(stmt).unique())

        # Pre-load active badge labels
        badge_defs = {b.key: b for b in self.db.scalars(select(BadgeLabel).where(BadgeLabel.enabled.is_(True))).all()}

        processed_items = []
        for dep in all_candidates:
            active_holds = get_active_holds_count(self.db, dep.id)
            available = compute_available_seats(dep, active_holds)
            status_val = compute_departure_status(dep, available, today=today)

            # Skip completed or cancelled departures
            if status_val in (STATUS_COMPLETED, STATUS_CANCELLED):
                continue

            # Filter: available_only
            if available_only and available <= 0:
                continue

            # Filter: guaranteed_only
            if guaranteed_only and status_val not in (STATUS_GUARANTEED, STATUS_GUARANTEED_FEW_SEATS):
                continue

            # Filter: tags (all requested tags must be present)
            dep_tag_slugs = set(dep.tags or [])
            if dep.tag_objects:
                dep_tag_slugs.update(t.slug for t in dep.tag_objects)

            if tags:
                if not all(t in dep_tag_slugs for t in tags):
                    continue

            # Filter: leader_language (by language code e.g. "te", "ta", "hi", "en")
            leader_lang_codes = set()
            leader_lang_names = []
            if dep.tour_leader:
                if dep.tour_leader.spoken_languages:
                    leader_lang_codes.update(l.code.lower() for l in dep.tour_leader.spoken_languages)
                    leader_lang_names.extend(l.name for l in dep.tour_leader.spoken_languages)
                # also check languages array on TourLeader
                for l_str in (dep.tour_leader.languages or []):
                    leader_lang_names.append(l_str)
                    if len(l_str) == 2:
                        leader_lang_codes.add(l_str.lower())
                    elif l_str.lower() in ("english", "en"):
                        leader_lang_codes.add("en")
                    elif l_str.lower() in ("tamil", "ta"):
                        leader_lang_codes.add("ta")
                    elif l_str.lower() in ("hindi", "hi"):
                        leader_lang_codes.add("hi")
                    elif l_str.lower() in ("telugu", "te"):
                        leader_lang_codes.add("te")
                    elif l_str.lower() in ("malayalam", "ml"):
                        leader_lang_codes.add("ml")
                    elif l_str.lower() in ("kannada", "kn"):
                        leader_lang_codes.add("kn")

            if leader_language:
                req_code = leader_language.strip().lower()
                if req_code not in leader_lang_codes:
                    continue

            # Price calculation
            pkg = dep.package
            effective_price, is_early_bird = pricing_service.get_departure_effective_price(dep, pkg, today=today)
            original_price = (dep.price or dep.price_override or pkg.base_price) if is_early_bird else None

            # Filter: min_price / max_price (in paise)
            if min_price is not None and effective_price < min_price:
                continue
            if max_price is not None and effective_price > max_price:
                continue

            # Clean price_by_room (only non-null values)
            clean_room_prices = None
            if dep.price_by_room and isinstance(dep.price_by_room, dict):
                filtered_room = {k: v for k, v in dep.price_by_room.items() if v is not None and v > 0}
                if filtered_room:
                    clean_room_prices = filtered_room

            # Calculate badges
            badges = []
            if is_early_bird and "early_bird" in badge_defs:
                b = badge_defs["early_bird"]
                badges.append({"key": b.key, "label": (b.labels or {}).get(lang, "Early bird"), "colour": b.colour})
            if status_val in (STATUS_GUARANTEED, STATUS_GUARANTEED_FEW_SEATS) and "guaranteed" in badge_defs:
                b = badge_defs["guaranteed"]
                badges.append({"key": b.key, "label": (b.labels or {}).get(lang, "Guaranteed departure"), "colour": b.colour})
            if available <= self.settings.few_seats_threshold and available > 0 and "few_seats" in badge_defs:
                b = badge_defs["few_seats"]
                badges.append({"key": b.key, "label": (b.labels or {}).get(lang, "Few seats left"), "colour": b.colour})
            elif available == 0 and "sold_out" in badge_defs:
                b = badge_defs["sold_out"]
                badges.append({"key": b.key, "label": (b.labels or {}).get(lang, "Sold out"), "colour": b.colour})

            dest_name = pkg.destination.name if pkg.destination else None
            chip = PackageChip(
                id=pkg.id,
                slug=pkg.slug,
                title=pkg.title,
                cover_image=pkg.cover_image or "",
                days=pkg.duration_days,
                nights=pkg.duration_nights,
                destination=dest_name,
                category=pkg.category,
            )

            tl_summary = None
            if dep.tour_leader:
                tl_summary = TourLeaderSummary(
                    name=dep.tour_leader.name,
                    photo=dep.tour_leader.photo,
                    languages=list(set(leader_lang_names)),
                )

            # Translated tags
            tag_labels = []
            if dep.tag_objects:
                for to in dep.tag_objects:
                    lbl = (to.labels or {}).get(lang, to.slug)
                    tag_labels.append(lbl)
            elif dep.tags:
                tag_labels = list(dep.tags)

            item = PublicDepartureItem(
                id=dep.id,
                package=chip,
                start_date=dep.start_date,
                end_date=dep.end_date,
                city=dep.departure_city,
                departure_city=dep.departure_city,
                price=effective_price,
                price_from=effective_price,
                original_price=original_price,
                price_by_room=clean_room_prices,
                seats_left=available,
                capacity=dep.capacity,
                status=status_val,
                featured=bool(dep.featured),
                badges=badges,
                tags=tag_labels,
                tour_leader=tl_summary,
            )
            processed_items.append((item, dep.booked, pkg.rating or 0.0))

        # Sort
        if sort == "price_asc":
            processed_items.sort(key=lambda x: x[0].price)
        elif sort == "price_desc":
            processed_items.sort(key=lambda x: x[0].price, reverse=True)
        elif sort == "seats_left":
            processed_items.sort(key=lambda x: x[0].seats_left)
        elif sort == "popularity":
            processed_items.sort(key=lambda x: (x[1], x[2]), reverse=True)
        elif sort == "featured":
            processed_items.sort(key=lambda x: (not x[0].featured, x[0].start_date))
        else:  # "date" default (featured first if date sort requested on home or default)
            processed_items.sort(key=lambda x: (not x[0].featured, x[0].start_date))

        total = len(processed_items)
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paged_items = [p[0] for p in processed_items[start_idx:end_idx]]

        return PublicDeparturesResponse(
            items=paged_items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_facets(self, today: date | None = None) -> DeparturesFacets:
        """
        Calculates facet options and counts:
        - cities with counts
        - months with counts (YYYY-MM)
        - destinations with rolled-up departure counts
        - price range (min/max)
        - tags with counts
        - leader languages with counts
        """
        now = time.time()
        cache_key = "public_departures_facets"
        if cache_key in _facets_cache:
            ts, cached_data = _facets_cache[cache_key]
            if now - ts < FACET_CACHE_TTL:
                return cached_data

        if today is None:
            today = date.today()

        stmt = self._get_active_future_departures_query(today=today)
        departures = list(self.db.scalars(stmt).unique())

        city_counts: dict[str, int] = {}
        month_counts: dict[str, int] = {}
        tag_counts: dict[str, int] = {}
        leader_lang_counts: dict[str, int] = {}
        prices = []

        all_dests = self.db.execute(select(Destination.id, Destination.slug, Destination.name, Destination.parent_id)).all()
        dest_meta = {d.id: (d.slug, d.name, d.parent_id) for d in all_dests}
        dest_deps_count: dict[int, int] = {}

        for dep in departures:
            pkg = dep.package
            effective_price, _ = pricing_service.get_departure_effective_price(dep, pkg, today=today)
            prices.append(effective_price)

            # City count
            c = dep.departure_city.strip()
            city_counts[c] = city_counts.get(c, 0) + 1

            # Month count
            m_key = dep.start_date.strftime("%Y-%m")
            month_counts[m_key] = month_counts.get(m_key, 0) + 1

            # Tags
            dep_tag_slugs = set(dep.tags or [])
            if dep.tag_objects:
                dep_tag_slugs.update(t.slug for t in dep.tag_objects)
            for t in dep_tag_slugs:
                tag_counts[t] = tag_counts.get(t, 0) + 1

            # Leader languages
            if dep.tour_leader:
                seen_langs = set()
                for l in dep.tour_leader.spoken_languages:
                    seen_langs.add(l.code.lower())
                for l_str in (dep.tour_leader.languages or []):
                    if len(l_str) == 2:
                        seen_langs.add(l_str.lower())
                    elif l_str.lower() in ("english", "en"):
                        seen_langs.add("en")
                    elif l_str.lower() in ("tamil", "ta"):
                        seen_langs.add("ta")
                    elif l_str.lower() in ("hindi", "hi"):
                        seen_langs.add("hi")
                    elif l_str.lower() in ("telugu", "te"):
                        seen_langs.add("te")
                    elif l_str.lower() in ("malayalam", "ml"):
                        seen_langs.add("ml")
                    elif l_str.lower() in ("kannada", "kn"):
                        seen_langs.add("kn")
                for code in seen_langs:
                    leader_lang_counts[code] = leader_lang_counts.get(code, 0) + 1

            # Destination
            if pkg.destination_id:
                dest_deps_count[pkg.destination_id] = dest_deps_count.get(pkg.destination_id, 0) + 1

        rolled_dest_counts: dict[str, tuple[str, int]] = {}
        for d_id, (d_slug, d_name, _) in dest_meta.items():
            descendant_ids = self.dest_repo.get_descendant_ids(d_id)
            total_for_dest = sum(dest_deps_count.get(sub_id, 0) for sub_id in descendant_ids)
            if total_for_dest > 0:
                rolled_dest_counts[d_slug] = (d_name, total_for_dest)

        cities_facet = [FacetCount(value=k, count=v) for k, v in sorted(city_counts.items())]
        months_facet = []
        for m_str in sorted(month_counts.keys()):
            y, m = map(int, m_str.split("-"))
            label = datetime(y, m, 1).strftime("%B %Y")
            months_facet.append(MonthFacet(month=m_str, label=label, count=month_counts[m_str]))

        destinations_facet = [
            DestinationFacet(slug=slug, name=name_count[0], count=name_count[1])
            for slug, name_count in sorted(rolled_dest_counts.items(), key=lambda x: x[1][1], reverse=True)
        ]

        tags_facet = [FacetCount(value=k, count=v) for k, v in sorted(tag_counts.items(), key=lambda x: x[1], reverse=True)]
        leader_langs_facet = [FacetCount(value=k, count=v) for k, v in sorted(leader_lang_counts.items(), key=lambda x: x[1], reverse=True)]

        price_range = {
            "min": min(prices) if prices else 0,
            "max": max(prices) if prices else 0,
        }

        facets = DeparturesFacets(
            cities=cities_facet,
            departure_cities=cities_facet,
            months=months_facet,
            destinations=destinations_facet,
            price_range=price_range,
            tags=tags_facet,
            leader_languages=leader_langs_facet,
        )
        return facets

    def get_next_departure_for_package(self, package_id: int, today: date | None = None) -> dict | None:
        """
        Calculates the earliest available future departure for a package.
        """
        if today is None:
            today = date.today()

        stmt = (
            self._get_active_future_departures_query(today=today)
            .where(Departure.package_id == package_id)
            .order_by(Departure.start_date.asc())
        )
        deps = list(self.db.scalars(stmt).unique())
        for dep in deps:
            active_holds = get_active_holds_count(self.db, dep.id)
            available = compute_available_seats(dep, active_holds)
            status_val = compute_departure_status(dep, available, today=today)
            if status_val in (STATUS_COMPLETED, STATUS_CANCELLED, "CLOSED"):
                continue
            effective_price, _ = pricing_service.get_departure_effective_price(dep, dep.package, today=today)
            return {
                "date": dep.start_date.isoformat(),
                "seats_left": available,
                "price": effective_price,
            }
        return None

    def get_upcoming_departures_counts_by_destination(self, today: date | None = None) -> dict[int, int]:
        """
        Returns a mapping of {destination_id: rolled_up_departure_count}.
        """
        if today is None:
            today = date.today()

        stmt = self._get_active_future_departures_query(today=today)
        departures = list(self.db.scalars(stmt).unique())

        dest_deps_count: dict[int, int] = {}
        for dep in departures:
            pkg = dep.package
            if pkg.destination_id:
                dest_deps_count[pkg.destination_id] = dest_deps_count.get(pkg.destination_id, 0) + 1

        all_dests = self.db.execute(select(Destination.id, Destination.parent_id)).all()
        dest_meta = {d.id: d.parent_id for d in all_dests}

        rolled_map: dict[int, int] = {}
        for d_id in dest_meta:
            descendant_ids = self.dest_repo.get_descendant_ids(d_id)
            total = sum(dest_deps_count.get(sub_id, 0) for sub_id in descendant_ids)
            rolled_map[d_id] = total
        return rolled_map

    def get_calendar(self, month: str, today: date | None = None) -> DeparturesCalendarResponse:
        if today is None:
            today = date.today()

        try:
            y, m = map(int, month.split("-"))
            last_day = calendar.monthrange(y, m)[1]
            m_start = date(y, m, 1)
            m_end = date(y, m, last_day)
        except ValueError:
            return DeparturesCalendarResponse(month=month, days=[])

        stmt = (
            self._get_active_future_departures_query(today=today)
            .where(Departure.start_date.between(m_start, m_end))
        )
        departures = list(self.db.scalars(stmt).unique())

        day_stats: dict[str, tuple[int, int]] = {}
        for dep in departures:
            d_str = dep.start_date.isoformat()
            price, _ = pricing_service.get_departure_effective_price(dep, dep.package, today=today)
            if d_str not in day_stats:
                day_stats[d_str] = (1, price)
            else:
                curr_cnt, curr_min = day_stats[d_str]
                day_stats[d_str] = (curr_cnt + 1, min(curr_min, price))

        days_list = []
        for day_num in range(1, last_day + 1):
            curr_d_str = f"{y:04d}-{m:02d}-{day_num:02d}"
            cnt, lowest = day_stats.get(curr_d_str, (0, None))
            days_list.append(CalendarDayItem(
                date=curr_d_str,
                departure_count=cnt,
                lowest_price=lowest,
            ))

        return DeparturesCalendarResponse(month=month, days=days_list)

    def get_departure_detail(self, departure_id: int, lang: str = "en", today: date | None = None, preview: bool = False) -> DepartureDetailOut:
        if today is None:
            today = date.today()

        stmt = (
            select(Departure)
            .join(Package, Departure.package_id == Package.id)
            .options(
                joinedload(Departure.package).joinedload(Package.destination),
                joinedload(Departure.tour_leader).joinedload(TourLeader.spoken_languages),
                joinedload(Departure.tag_objects),
            )
            .where(Departure.id == departure_id)
        )
        dep = self.db.scalar(stmt)
        if not dep:
            raise NotFoundError(f"Departure {departure_id} not found")

        if not preview:
            if dep.package.status != PackageStatus.PUBLISHED or not dep.is_active or dep.hidden or dep.status == STATUS_CANCELLED:
                raise NotFoundError("Departure not found or currently unavailable")

        active_holds = get_active_holds_count(self.db, dep.id)
        available = compute_available_seats(dep, active_holds)
        status_val = compute_departure_status(dep, available, today=today)

        pkg = dep.package
        effective_price, is_early_bird = pricing_service.get_departure_effective_price(dep, pkg, today=today)
        original_price = (dep.price or dep.price_override or pkg.base_price) if is_early_bird else None

        chip = PackageChip(
            id=pkg.id,
            slug=pkg.slug,
            title=pkg.title,
            cover_image=pkg.cover_image or "",
            days=pkg.duration_days,
            nights=pkg.duration_nights,
            destination=pkg.destination.name if pkg.destination else None,
            category=pkg.category,
        )

        clean_room_prices = {}
        if dep.price_by_room and isinstance(dep.price_by_room, dict):
            clean_room_prices = {k: v for k, v in dep.price_by_room.items() if v is not None and v > 0}

        tag_labels = []
        if dep.tag_objects:
            for to in dep.tag_objects:
                tag_labels.append((to.labels or {}).get(lang, to.slug))
        elif dep.tags:
            tag_labels = list(dep.tags)

        return DepartureDetailOut(
            id=dep.id,
            package=chip,
            start_date=dep.start_date,
            end_date=dep.end_date,
            city=dep.departure_city,
            departure_city=dep.departure_city,
            price_from=effective_price,
            original_price=original_price,
            price_by_room=clean_room_prices,
            seats_left=available,
            capacity=dep.capacity,
            booked=dep.booked,
            active_holds=active_holds,
            status=status_val,
            tags=tag_labels,
            tour_leader=TourLeaderOut.model_validate(dep.tour_leader) if dep.tour_leader else None,
            hold_hours=self.settings.hold_hours,
            sales_closed=dep.sales_closed,
            notes=dep.notes,
            pickup_point=dep.pickup_point,
            pickup_time=dep.pickup_time,
            transport_mode=dep.transport_mode,
            flight_included=bool(dep.flight_included),
            itinerary_summary=pkg.itinerary or [],
            inclusions=pkg.inclusions or [],
            exclusions=pkg.exclusions or [],
        )
