from datetime import date
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_optional_user, require_permission
from app.exceptions.errors import BadRequestError, NotFoundError
from app.models import Departure, DepartureCity, GroupRequest, Language, Lead, NotifyRequest, TourLeader, TourTag, BadgeLabel, User, Waitlist
from app.schemas.group_tour import (
    DepartureDetailOut,
    DepartureIn,
    DepartureOut,
    DeparturesCalendarResponse,
    DeparturesFacets,
    GroupRequestIn,
    GroupRequestOut,
    GroupToursConfigResponse,
    NotifyRequestIn,
    NotifyRequestOut,
    PublicDeparturesResponse,
    SeatHoldCreateIn,
    SeatHoldOut,
    TourLeaderIn,
    TourLeaderOut,
    WaitlistCreateIn,
    WaitlistOut,
    DepartureCityOut,
    TourTagOut,
    LanguageOut,
    BadgeLabelOut,
)
from app.services.departure_service import (
    DepartureService,
    compute_available_seats,
    compute_departure_status,
    get_active_holds_count,
    release_expired_holds,
)
from app.services.group_tours_cache import get_cached_config, set_cached_config
from app.services.public_departures_service import PublicDeparturesService
from app.config.settings import get_settings

router = APIRouter(tags=["Group Tours & Departures"])


# ==============================================================================
# GET /group-tours/config (Cached 60s, invalidated on admin write)
# ==============================================================================

@router.get("/group-tours/config", response_model=GroupToursConfigResponse)
def get_group_tours_config(
    preview: bool = Query(False, description="Preview unpublished draft if staff"),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    """
    Returns active cities, filter tags, languages in use, badge labels, display settings,
    content translations, filter ordering, and SEO.
    Drafts are only returned when preview=true and caller is staff.
    """
    is_staff = isinstance(user, User) and user.role in ["SUPER_ADMIN", "ADMIN", "CONTENT_EDITOR", "TRAVEL_PLANNER", "SALES_EXECUTIVE"]
    is_preview_req = bool(preview) if isinstance(preview, bool) else False
    is_preview_active = bool(is_preview_req and is_staff)

    if not is_preview_active:
        cached = get_cached_config()
        if cached:
            return cached

    from app.services.group_tour_page_settings_service import GroupTourPageSettingsService
    page_svc = GroupTourPageSettingsService(db)
    effective_setting = page_svc.get_effective_setting(preview=is_preview_active, is_staff=is_staff)

    settings = get_settings()

    # 1. Active cities
    from sqlalchemy import select
    cities = list(db.scalars(select(DepartureCity).where(DepartureCity.active.is_(True)).order_by(DepartureCity.sort_order.asc())).all())

    # 2. Filter tags
    tags = list(db.scalars(select(TourTag).where(TourTag.active.is_(True), TourTag.show_in_filter.is_(True)).order_by(TourTag.sort_order.asc())).all())

    # 3. Languages in use (languages associated with at least one active tour leader)
    from app.models.group_tour import tour_leader_languages
    used_lang_ids = list(db.scalars(select(tour_leader_languages.c.language_id).distinct()).all())
    langs_in_use = []
    if used_lang_ids:
        langs_in_use = list(db.scalars(select(Language).where(Language.id.in_(used_lang_ids)).order_by(Language.sort_order.asc())).all())

    # 4. Badge labels
    badges = list(db.scalars(select(BadgeLabel).order_by(BadgeLabel.id.asc())).all())

    # 5. Display settings (combining system settings with page display config)
    page_display = dict(effective_setting.display or {})
    display_settings = {
        "few_seats_threshold": page_display.get("few_seats_threshold", settings.few_seats_threshold),
        "seats_bar_amber_percent": page_display.get("seats_bar_amber_percent", settings.seats_bar_amber_percent),
        "seats_bar_red_percent": page_display.get("seats_bar_red_percent", settings.seats_bar_red_percent),
        "hide_past_days": settings.hide_past_days,
        "default_hold_hours": page_display.get("hold_hours", settings.default_hold_hours),
        "sales_cutoff_days": page_display.get("sales_cutoff_days", settings.sales_cutoff_days),
        "show_tour_leader": page_display.get("show_tour_leader", True),
        "show_seats_bar": page_display.get("show_seats_bar", True),
        "show_early_bird_price": page_display.get("show_early_bird_price", True),
        "show_sold_out": page_display.get("show_sold_out", True),
        "default_view": page_display.get("default_view", "cards"),
        "default_sort": page_display.get("default_sort", "date"),
        "page_size": page_display.get("page_size", 9),
        "max_seats_per_hold": page_display.get("max_seats_per_hold", 6),
    }

    res = GroupToursConfigResponse(
        cities=[DepartureCityOut.model_validate(c) for c in cities],
        filter_tags=[TourTagOut.model_validate(t) for t in tags],
        languages_in_use=[LanguageOut.model_validate(l) for l in langs_in_use],
        badge_labels=[BadgeLabelOut.model_validate(b) for b in badges],
        display_settings=display_settings,
        content=effective_setting.content or {},
        filters_config=effective_setting.filters or {},
        seo=effective_setting.seo or {},
        is_preview=is_preview_active,
        version=effective_setting.version,
    )
    if not is_preview_active:
        set_cached_config(res)
    return res


# ==============================================================================
# PHASE GT2 & GA1 PUBLIC DEPARTURES ENDPOINTS
# ==============================================================================

@router.get("/departures", response_model=PublicDeparturesResponse)
def list_public_departures(
    month: str | None = Query(None, description="Month in YYYY-MM format"),
    date_from: date | None = Query(None, description="Earliest start date"),
    date_to: date | None = Query(None, description="Latest start date"),
    departure_city: str | None = Query(None, description="Departure city"),
    destination: str | None = Query(None, description="Destination slug (rolls up all descendants)"),
    package_id: int | None = Query(None, description="Filter by specific package ID"),
    category: str | None = Query(None, description="Package category"),
    min_price: int | None = Query(None, description="Min price in paise"),
    max_price: int | None = Query(None, description="Max price in paise"),
    days: int | None = Query(None, description="Package duration days"),
    tags: list[str] | None = Query(None, description="Departure tags (multi-select)"),
    guaranteed_only: bool = Query(False, description="Filter only departures that are GUARANTEED"),
    available_only: bool = Query(False, description="Filter only departures with available seats > 0"),
    leader_language: str | None = Query(None, description="Filter departures by Tour Leader language code (e.g. te, ta, hi, en)"),
    sort: str = Query("date", description="Sort by date, price_asc, price_desc, seats_left, popularity"),
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    lang: str = Query("en", description="Language code for translated tags & badges: en, ta, hi"),
    preview: bool = Query(False, description="Staff-only preview mode to view hidden/inactive departures"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    # Only staff can use preview mode
    is_staff = user and user.role in ("ADMIN", "SUPERADMIN")
    active_preview = bool(preview and is_staff)

    svc = PublicDeparturesService(db)
    return svc.list_public_departures(
        month=month,
        date_from=date_from,
        date_to=date_to,
        departure_city=departure_city,
        destination_slug=destination,
        package_id=package_id,
        category=category,
        min_price=min_price,
        max_price=max_price,
        days=days,
        tags=tags,
        guaranteed_only=guaranteed_only,
        available_only=available_only,
        leader_language=leader_language,
        sort=sort,
        page=page,
        page_size=page_size,
        lang=lang,
        preview=active_preview,
    )


@router.get("/departures/facets", response_model=DeparturesFacets)
def get_departures_facets(db: Session = Depends(get_db)):
    svc = PublicDeparturesService(db)
    return svc.get_facets()


@router.get("/departures/calendar", response_model=DeparturesCalendarResponse)
def get_departures_calendar(
    month: str = Query(..., description="Month in YYYY-MM format"),
    db: Session = Depends(get_db),
):
    svc = PublicDeparturesService(db)
    return svc.get_calendar(month=month)


@router.get("/departures/{departure_id}", response_model=DepartureDetailOut)
def get_departure_detail(
    departure_id: int,
    lang: str = Query("en"),
    preview: bool = Query(False),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    is_staff = user and user.role in ("ADMIN", "SUPERADMIN")
    active_preview = bool(preview and is_staff)
    svc = PublicDeparturesService(db)
    return svc.get_departure_detail(departure_id, lang=lang, preview=active_preview)


@router.get("/packages/{package_id}/departures", response_model=PublicDeparturesResponse)
def get_package_departures(
    package_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
):
    svc = PublicDeparturesService(db)
    return svc.list_public_departures(package_id=package_id, page=page, page_size=page_size)


# ==============================================================================
# RESERVATION & HOLDS
# ==============================================================================

@router.post("/departures/{departure_id}/hold", response_model=SeatHoldOut, status_code=status.HTTP_201_CREATED)
def create_seat_hold(
    departure_id: int,
    data: SeatHoldCreateIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    svc = DepartureService(db)
    user_id = user.id if user else data.user_id
    hold = svc.create_hold(
        departure_id=departure_id,
        seats=data.seats,
        session_id=data.session_id,
        user_id=user_id,
    )
    return SeatHoldOut.model_validate(hold)


@router.post("/departures/{departure_id}/waitlist", response_model=WaitlistOut, status_code=status.HTTP_201_CREATED)
def join_departure_waitlist(
    departure_id: int,
    data: WaitlistCreateIn,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):
    svc = DepartureService(db)
    user_id = user.id if user else data.user_id
    w = svc.join_waitlist(
        departure_id=departure_id,
        name=data.name,
        mobile=data.mobile,
        email=data.email,
        seats=data.seats,
        user_id=user_id,
    )
    return WaitlistOut.model_validate(w)


@router.post("/notify-requests", response_model=NotifyRequestOut, status_code=status.HTTP_201_CREATED)
def create_notify_request(
    data: NotifyRequestIn,
    db: Session = Depends(get_db),
):
    req = NotifyRequest(
        package_id=data.package_id,
        destination_id=data.destination_id,
        mobile=data.mobile,
        email=data.email,
        month=data.month,
    )
    db.add(req)
    # create lead
    lead = Lead(
        name=f"Notify Request ({data.email})",
        email=data.email,
        mobile=data.mobile,
        source="NOTIFY_ME",
        status="NEW",
    )
    db.add(lead)
    db.commit()
    db.refresh(req)
    return NotifyRequestOut.model_validate(req)


@router.post("/group-requests", response_model=GroupRequestOut, status_code=status.HTTP_201_CREATED)
def create_group_request(
    data: GroupRequestIn,
    db: Session = Depends(get_db),
):
    from app.models import User
    from app.models.enums import Role
    sales_rep = db.query(User).filter(User.role.in_([Role.SALES_EXECUTIVE, Role.ADMIN, Role.SUPER_ADMIN]), User.is_active.is_(True)).first()

    lead = Lead(
        name=data.name,
        mobile=data.mobile,
        email="",
        destination=data.destination,
        source="GROUP_REQUEST",
        status="NEW",
        assigned_to=sales_rep.id if sales_rep else None,
        message=f"Private Group Enquiry: {data.people} people to {data.destination}. Dates: {data.preferred_dates or 'Flexible'}. Notes: {data.notes or ''}",
    )
    db.add(lead)
    db.flush()

    req = GroupRequest(
        name=data.name,
        mobile=data.mobile,
        destination=data.destination,
        people=data.people,
        preferred_dates=data.preferred_dates,
        notes=data.notes,
        lead_id=lead.id,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return GroupRequestOut.model_validate(req)


# Sub-routers for backwards compatibility with routes.py
notify_router = APIRouter(tags=["Notify Requests"])
group_req_router = APIRouter(tags=["Group Requests"])
tour_leader_router = APIRouter(tags=["Tour Leaders"])

