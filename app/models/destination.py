from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Destination(Base, TimestampMixin):
    __tablename__ = "destinations"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("destinations.id", ondelete="SET NULL"), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(30), default="city", index=True)  # region | zone | state | country | city
    name: Mapped[str] = mapped_column(String(120), index=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    image_url: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", index=True)
    is_coming_soon: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # Self-referential tree relationships
    parent = relationship("Destination", remote_side=[id], back_populates="children")
    children = relationship("Destination", back_populates="parent", cascade="all, delete-orphan", order_by="Destination.sort_order, Destination.name")
    regions = relationship("Region", back_populates="destination", cascade="all, delete-orphan", order_by="Region.display_order, Region.name")
    packages = relationship("Package", back_populates="destination")

    # Compatibility properties
    @property
    def kind(self) -> str:
        # Check root or self
        curr = self
        visited = set()
        while curr is not None and getattr(curr, "id", None) not in visited:
            visited.add(getattr(curr, "id", None))
            if getattr(curr, "slug", "") == "international":
                return "international"
            if getattr(curr, "slug", "") == "india":
                return "domestic"
            curr = getattr(curr, "parent", None)
        return "international" if getattr(self, "type", "") in ("country", "continent", "region") and getattr(self, "slug", "") != "india" else "domestic"

    @property
    def country(self) -> str:
        return self.name

    @property
    def cover_image(self) -> str:
        return self.image_url

    @cover_image.setter
    def cover_image(self, val: str):
        self.image_url = val

    @property
    def hero_image(self) -> str:
        return self.image_url

    @hero_image.setter
    def hero_image(self, val: str):
        self.image_url = val

    @property
    def display_order(self) -> int:
        return self.sort_order

    @display_order.setter
    def display_order(self, val: int):
        self.sort_order = val
