from datetime import date
from pydantic import BaseModel


class PublicDestinationPreview(BaseModel):
    id: int
    name: str
    slug: str
    type: str
    kind: str
    country_or_state: str = ""
    image_url: str
    description: str
    highlights: list[str] = []
    is_coming_soon: bool
    package_count: int
    upcoming_departures_count: int


class PublicCategoryPreview(BaseModel):
    id: int
    name: str
    slug: str
    description: str
    package_count: int


class PublicPackagePreview(BaseModel):
    """Sanitized public showcase projection — excludes itinerary and private pricing."""

    id: int
    title: str
    slug: str
    category: str
    summary: str
    cover_image: str
    duration_days: int
    duration_nights: int
    themes: list[str] = []
    highlights: list[str] = []
    destination_name: str | None = None
    destination_slug: str | None = None
    is_trending: bool = False


class PublicGroupTourPreview(BaseModel):
    """Sanitized upcoming group tour preview — excludes raw pricing and passenger PII."""

    departure_id: int
    package_title: str
    package_slug: str
    destination_name: str | None = None
    departure_city: str
    start_date: date
    end_date: date | None = None
    duration_days: int
    status_label: str
    tour_leader_name: str | None = None
    cover_image: str = ""
    tags: list[str] = []


class LandingPublicMetrics(BaseModel):
    published_destinations_count: int
    published_packages_count: int
    upcoming_group_tours_count: int


class LandingPublicResponse(BaseModel):
    metrics: LandingPublicMetrics
    destinations: list[PublicDestinationPreview]
    categories: list[PublicCategoryPreview]
    featured_packages: list[PublicPackagePreview]
    upcoming_group_tours: list[PublicGroupTourPreview]
