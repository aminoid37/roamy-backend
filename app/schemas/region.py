from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class RegionBase(BaseModel):
    name: str
    slug: str | None = None
    destination_id: int
    description: str = ""
    cover_image: str = ""
    status: str = "ACTIVE"
    display_order: int = 0


class RegionIn(RegionBase):
    pass


class RegionOut(RegionBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    package_count: int = 0
    min_price: int | None = None
