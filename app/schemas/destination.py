from pydantic import BaseModel, ConfigDict


class DestinationBase(BaseModel):
    name: str
    slug: str | None = None
    type: str = "city"  # region | zone | state | country | city
    parent_id: int | None = None
    image_url: str = ""
    description: str = ""
    sort_order: int = 0
    is_active: bool = True
    status: str = "ACTIVE"
    is_coming_soon: bool = False
    kind: str | None = None
    country: str | None = None
    best_months: list[int] | None = None
    is_trending: bool = False


class DestinationIn(DestinationBase):
    pass


class BreadcrumbItem(BaseModel):
    id: int
    name: str
    slug: str
    type: str


class DestinationNode(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None = None
    type: str
    name: str
    slug: str
    image_url: str = ""
    description: str = ""
    sort_order: int = 0
    is_active: bool = True
    status: str = "ACTIVE"
    is_coming_soon: bool = False
    package_count: int = 0
    upcoming_departures_count: int = 0
    min_price: int | None = None  # in paise


class DestinationDetail(DestinationNode):
    breadcrumbs: list[BreadcrumbItem] = []
    children: list[DestinationNode] = []


class DestinationSearchResult(BaseModel):
    id: int
    name: str
    slug: str
    type: str
    path: str  # e.g. "Madurai, Tamil Nadu, South India, India"
    image_url: str = ""
    package_count: int = 0
    min_price: int | None = None


# Compatibility schema for legacy packages/frontend embedding
class DestinationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    type: str = "city"
    parent_id: int | None = None
    image_url: str = ""
    description: str = ""
    package_count: int = 0
    min_price: int | None = None
