from datetime import datetime
from pydantic import BaseModel, ConfigDict


class PackageCategoryBase(BaseModel):
    name: str
    slug: str | None = None
    description: str = ""
    status: str = "ACTIVE"
    display_order: int = 0


class PackageCategoryIn(PackageCategoryBase):
    pass


class PackageCategoryOut(PackageCategoryBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    created_at: datetime | None = None
    updated_at: datetime | None = None
    package_count: int = 0
