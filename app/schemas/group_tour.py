from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field


# ==============================================================================
# GA1 NEW SCHEMAS: Language, DepartureCity, TourTag, BadgeLabel
# ==============================================================================

class LanguageBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=10)
    name: str = Field(..., min_length=1, max_length=80)
    native_name: str = Field(..., min_length=1, max_length=80)
    active: bool = True
    sort_order: int = 0


class LanguageIn(LanguageBase):
    pass


class LanguageOut(LanguageBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None


class DepartureCityBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    state: str | None = None
    code: str | None = None
    active: bool = True
    sort_order: int = 0


class DepartureCityIn(DepartureCityBase):
    pass


class DepartureCityOut(DepartureCityBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None


class TourTagBase(BaseModel):
    slug: str = Field(..., min_length=1, max_length=60)
    labels: dict = Field(default_factory=dict)  # {"en": "...", "ta": "...", "hi": "..."}
    colour: str = "#4f46e5"
    icon: str | None = None
    show_in_filter: bool = True
    show_as_badge: bool = True
    sort_order: int = 0
    active: bool = True


class TourTagIn(TourTagBase):
    pass


class TourTagOut(TourTagBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None


class BadgeLabelBase(BaseModel):
    key: str = Field(..., min_length=1, max_length=50)
    labels: dict = Field(default_factory=dict)  # {"en": "...", "ta": "...", "hi": "..."}
    colour: str = "#10b981"
    enabled: bool = True


class BadgeLabelIn(BadgeLabelBase):
    pass


class BadgeLabelOut(BadgeLabelBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None


class ReorderItem(BaseModel):
    id: int
    sort_order: int


class ReorderIn(BaseModel):
    items: list[ReorderItem]


# ==============================================================================
# TOUR LEADER SCHEMAS
# ==============================================================================

class TourLeaderBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    photo: str | None = None
    phone: str | None = None
    email: str | None = None
    bio: dict | str | None = None
    experience_years: int = 1
    rating: float = 5.0
    active: bool = True
    languages: list[str] = []
    language_ids: list[int] = []


class TourLeaderIn(TourLeaderBase):
    pass


class TourLeaderOut(TourLeaderBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime | None = None
    spoken_languages: list[LanguageOut] = []


# ==============================================================================
# DEPARTURE SCHEMAS
# ==============================================================================

class PriceByRoom(BaseModel):
    twin: int | None = None
    triple: int | None = None
    single_supplement: int | None = None
    child_with_bed: int | None = None
    child_no_bed: int | None = None


class DepartureIn(BaseModel):
    package_id: int | None = None
    start_date: date
    end_date: date | None = None
    city_id: int | None = None
    departure_city: str | None = "Chennai"
    capacity: int = Field(30, ge=1)
    min_group_size: int = 15
    price: int | None = None  # in paise
    price_override: int | None = None
    early_bird_price: int | None = None
    early_bird_until: date | None = None
    price_by_room: PriceByRoom | dict | None = Field(default_factory=dict)
    tags: list[str] = []
    tag_ids: list[int] = []
    transport_mode: str = "flight"
    flight_included: bool = False
    pickup_point: str | None = None
    pickup_time: str | None = None
    tour_leader_id: int | None = None
    internal_notes: str | None = None
    featured: bool = False
    hidden: bool = False
    sales_closed: bool = False
    notes: str | None = None
    is_active: bool = True


class DepartureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    package_id: int
    start_date: date
    end_date: date | None = None
    city_id: int | None = None
    departure_city: str
    capacity: int
    booked: int
    blocked_seats: int = 0
    blocked_reason: str | None = None
    seats_left: int
    available_seats: int = 0
    active_holds: int = 0
    min_group_size: int
    price: int | None = None
    price_override: int | None = None
    early_bird_price: int | None = None
    early_bird_until: date | None = None
    price_by_room: dict | None = None
    tags: list[str] = []
    tag_objects: list[TourTagOut] = []
    transport_mode: str = "flight"
    flight_included: bool = False
    pickup_point: str | None = None
    pickup_time: str | None = None
    tour_leader_id: int | None = None
    tour_leader: TourLeaderOut | None = None
    internal_notes: str | None = None
    featured: bool = False
    hidden: bool = False
    sales_closed: bool = False
    notes: str | None = None
    is_active: bool = True
    status: str


# ==============================================================================
# SEAT HOLDS & WAITLISTS
# ==============================================================================

class SeatHoldCreateIn(BaseModel):
    seats: int = Field(1, ge=1, le=50)
    session_id: str = Field(..., min_length=3, max_length=100)
    user_id: int | None = None


class SeatHoldOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    departure_id: int
    user_id: int | None = None
    session_id: str
    seats: int
    expires_at: datetime
    status: str
    extended_count: int


class WaitlistCreateIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=10, max_length=20)
    email: str = Field(..., max_length=255)
    seats: int = Field(1, ge=1, le=50)
    user_id: int | None = None


class WaitlistOut(WaitlistCreateIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    departure_id: int
    status: str
    created_at: datetime


class NotifyRequestIn(BaseModel):
    package_id: int | None = None
    destination_id: int | None = None
    mobile: str = Field(..., min_length=10, max_length=20)
    email: str = Field(..., max_length=255)
    month: str | None = None


class NotifyRequestOut(NotifyRequestIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class GroupRequestIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    mobile: str = Field(..., min_length=10, max_length=20)
    destination: str = Field(..., min_length=2, max_length=120)
    people: int = Field(1, ge=1, le=500)
    preferred_dates: str | None = None
    notes: str | None = None


class GroupRequestOut(GroupRequestIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    lead_id: int | None = None
    created_at: datetime


# ==============================================================================
# PUBLIC DEPARTURES SCHEMAS
# ==============================================================================

class PackageChip(BaseModel):
    id: int
    slug: str
    title: str
    cover_image: str = ""
    days: int
    nights: int
    destination: str | None = None
    category: str | None = None


class TourLeaderSummary(BaseModel):
    name: str
    photo: str | None = None
    languages: list[str] = []


class PublicDepartureItem(BaseModel):
    id: int
    package: PackageChip
    start_date: date
    end_date: date | None = None
    city: str  # Departure city name
    departure_city: str
    price: int  # effective price (early bird if active else standard)
    price_from: int  # backward compat
    original_price: int | None = None  # only while early bird is active
    price_by_room: dict | None = None  # only non-null values
    seats_left: int
    capacity: int
    status: str
    featured: bool = False
    badges: list[dict] = []  # list of badges e.g. [{"key": "few_seats", "label": "Few seats left", "colour": "#..."}]
    tags: list[str] = []  # translated names or slugs
    tour_leader: TourLeaderSummary | None = None


class PublicDeparturesResponse(BaseModel):
    items: list[PublicDepartureItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class FacetCount(BaseModel):
    value: str
    label: str | None = None
    count: int


class MonthFacet(BaseModel):
    month: str  # YYYY-MM
    label: str  # e.g. "December 2026"
    count: int


class DestinationFacet(BaseModel):
    slug: str
    name: str
    count: int


class DeparturesFacets(BaseModel):
    cities: list[FacetCount] = []
    departure_cities: list[FacetCount] = []  # backward compat
    months: list[MonthFacet] = []
    destinations: list[DestinationFacet] = []
    price_range: dict = {}  # {"min": int, "max": int} in paise
    tags: list[FacetCount] = []
    leader_languages: list[FacetCount] = []


class CalendarDayItem(BaseModel):
    date: str  # YYYY-MM-DD
    departure_count: int
    lowest_price: int | None = None  # in paise


class DeparturesCalendarResponse(BaseModel):
    month: str
    days: list[CalendarDayItem]


class DepartureDetailOut(BaseModel):
    id: int
    package: PackageChip
    start_date: date
    end_date: date | None = None
    city: str = ""
    departure_city: str
    price_from: int
    original_price: int | None = None
    price_by_room: dict = {}
    seats_left: int
    capacity: int
    booked: int
    active_holds: int
    status: str
    badges: list[dict] = []
    tags: list[str] = []
    tour_leader: TourLeaderOut | None = None
    hold_hours: int
    sales_closed: bool
    notes: str | None = None
    pickup_point: str | None = None
    pickup_time: str | None = None
    transport_mode: str | None = None
    flight_included: bool = False
    itinerary_summary: list[dict] = []
    inclusions: list[str] = []
    exclusions: list[str] = []


class NextDepartureSummary(BaseModel):
    date: date
    seats_left: int
    price: int  # in paise


# ==============================================================================
# GROUP TOURS CONFIG RESPONSE (GET /group-tours/config)
# ==============================================================================

class GroupToursConfigResponse(BaseModel):
    cities: list[DepartureCityOut]
    filter_tags: list[TourTagOut]
    languages_in_use: list[LanguageOut]
    badge_labels: list[BadgeLabelOut]
    display_settings: dict
    content: dict = Field(default_factory=dict)
    filters_config: dict = Field(default_factory=dict)
    seo: dict = Field(default_factory=dict)
    is_preview: bool = False
    version: int = 1


# ==============================================================================
# ADMIN SCHEMAS (Phase GT3 & GA1)
# ==============================================================================

class AdminDepartureListItem(BaseModel):
    id: int
    package_id: int
    package_title: str
    package_slug: str
    package_cover_image: str = ""
    destination_name: str | None = None
    start_date: date
    end_date: date | None = None
    departure_city: str
    city_id: int | None = None
    city: str | None = None
    price: int | None = None
    price_from: int
    early_bird_price: int | None = None
    early_bird_until: date | None = None
    is_early_bird: bool = False
    capacity: int
    booked: int = 0
    confirmed: int = 0
    blocked_seats: int = 0
    held: int = 0
    available: int = 0
    status: str
    tags: list[str] = []
    tag_objects: list[dict] = []
    tour_leader_id: int | None = None
    tour_leader_name: str | None = None
    featured: bool = False
    hidden: bool = False
    sales_closed: bool = False
    is_active: bool = True


class QuickEditDepartureIn(BaseModel):
    price: int | None = Field(None, ge=10000, description="Price in paise (min 100 INR)")
    capacity: int | None = Field(None, ge=1, le=500, description="Capacity in seats")


class BulkActionIn(BaseModel):
    departure_ids: list[int] = Field(..., min_length=1)
    action: str = Field(..., description="close_sales, reopen, hide, show")


class BulkCreatePreviewItem(BaseModel):
    start_date: date
    end_date: date | None = None
    departure_city: str
    city_id: int | None = None
    capacity: int
    price: int
    selected: bool = True
    has_conflict: bool = False
    conflict_message: str | None = None


class BulkCreateIn(BaseModel):
    package_id: int
    weekdays: list[int] = Field(..., description="0=Monday, 6=Sunday")
    start_month: str = Field(..., description="YYYY-MM")
    weeks: int = Field(4, ge=1, le=52)
    end_date: date | None = None
    city_id: int | None = None
    departure_city: str = "Chennai"
    capacity: int = Field(30, ge=1)
    min_group_size: int = 15
    price: int | None = None
    price_override: int | None = None
    price_by_room: dict = {}
    tags: list[str] = []
    tag_ids: list[int] = []
    tour_leader_id: int | None = None
    internal_notes: str | None = None
    selected_dates: list[date] | None = None  # confirmed preview dates


class CloneDepartureIn(BaseModel):
    start_date: date | None = None


class RescheduleDepartureIn(BaseModel):
    new_start_date: date
    reason: str | None = None


class CancelDepartureIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class MoveTravellerIn(BaseModel):
    booking_id: int
    target_departure_id: int


class PassengerItem(BaseModel):
    booking_id: int
    booking_ref: str
    customer_name: str
    phone: str
    email: str
    adults: int
    children: int
    total_seats: int
    room_type: str = "twin"
    payment_status: str
    paid_amount: int
    total_amount: int
    travellers: list[dict] = []
    created_at: datetime


class ManualBookingIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=10, max_length=20)
    email: str | None = None
    seats: int = Field(1, ge=1, le=50)
    room_type: str = "twin"
    amount_paid: int = Field(..., ge=0, description="Amount paid in paise")
    payment_mode: str = Field("CASH", description="CASH, UPI, BANK_TRANSFER, CHEQUE")
    notes: str | None = None


class BlockSeatsIn(BaseModel):
    seats: int = Field(..., ge=1, description="Number of seats to block")
    reason: str = Field(..., min_length=2, max_length=255, description="Internal block reason")


class ChangeCapacityIn(BaseModel):
    capacity: int = Field(..., ge=1, description="New total capacity")


class WaitlistOfferSeatIn(BaseModel):
    hold_hours: int = Field(24, ge=1, le=168)


class DepartureAuditLogItem(BaseModel):
    id: int
    action: str
    performed_by_email: str | None = None
    details: dict = {}
    created_at: datetime


class DepartureAdminDetail(BaseModel):
    departure: DepartureOut
    package_title: str
    package_slug: str
    destination_name: str | None = None
    passengers: list[PassengerItem] = []
    holds: list[SeatHoldOut] = []
    waitlists: list[WaitlistOut] = []
