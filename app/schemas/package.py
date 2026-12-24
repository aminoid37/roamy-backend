from datetime import date
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.destination import DestinationOut
from app.schemas.region import RegionOut
from app.schemas.category import PackageCategoryOut


class PackageIn(BaseModel):
    title: str
    slug: str | None = None
    destination_id: int | None = None
    region_id: int | None = None
    category_id: int | None = None
    category: str = "international"
    summary: str = ""
    description: str = ""
    duration_days: int = Field(5, ge=1)
    duration_nights: int = Field(4, ge=0)
    base_price: int = Field(0, ge=0, description="paise per adult")
    cover_image: str = ""
    themes: list[str] = []
    suitable_for: list[str] = []
    highlights: list[str] = []
    itinerary: list[dict] = []
    inclusions: list[str | dict] = []
    exclusions: list[str | dict] = []
    departure_cities: list[str] = []
    rating: float = 0.0
    status: str = "DRAFT"
    is_trending: bool = False
    is_viral: bool = False
    is_premium_group: bool = False


class PackageUpdate(BaseModel):
    """Partial update schema so omitted fields are never reset to defaults."""
    title: str | None = None
    slug: str | None = None
    destination_id: int | None = None
    region_id: int | None = None
    category_id: int | None = None
    category: str | None = None
    summary: str | None = None
    description: str | None = None
    duration_days: int | None = Field(None, ge=1)
    duration_nights: int | None = Field(None, ge=0)
    base_price: int | None = Field(None, ge=0, description="paise per adult")
    cover_image: str | None = None
    themes: list[str] | None = None
    suitable_for: list[str] | None = None
    highlights: list[str] | None = None
    itinerary: list[dict] | None = None
    inclusions: list[str | dict] | None = None
    exclusions: list[str | dict] | None = None
    departure_cities: list[str] | None = None
    rating: float | None = None
    status: str | None = None
    is_trending: bool | None = None
    is_viral: bool | None = None
    is_premium_group: bool | None = None


class PackageOut(PackageIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    slug: str
    status: str
    destination: DestinationOut | None = None
    region: RegionOut | None = None
    package_category: PackageCategoryOut | None = None
    next_departure: dict | None = None


class DepartureIn(BaseModel):
    start_date: date
    departure_city: str = "Chennai"
    capacity: int = Field(30, ge=1)
    min_group_size: int = 15
    price_override: int | None = None


class DepartureOut(DepartureIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    package_id: int
    booked: int
    seats_left: int
    status: str


class QuoteIn(BaseModel):
    adults: int = Field(2, ge=1, le=50)
    children: int = Field(0, ge=0, le=50)
    children_with_bed: int = Field(0, ge=0, le=50)
    children_no_bed: int = Field(0, ge=0, le=50)
    single_rooms: int = Field(0, ge=0, le=20)
    room_type: str = "twin"
    departure_id: int | None = None


class WizardIn(BaseModel):
    destination: str | None = None
    kind: str | None = None                 # domestic | international
    traveller_type: str | None = None       # family | couple | friends | solo | seniors | corporate
    budget_per_person: int | None = None    # rupees
    days: int | None = None
    month: int | None = None
    experiences: list[str] = []


class PackageEventIn(BaseModel):
    event_type: str  # VIEW, ENQUIRY
    departure_id: int | None = None
    session_id: str | None = None


class PackageEventOut(BaseModel):
    id: int
    package_id: int
    departure_id: int | None
    event_type: str
    user_id: int | None
    session_id: str | None

    model_config = ConfigDict(from_attributes=True)

