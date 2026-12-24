from datetime import date
from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import PackageStatus


class Package(Base, TimestampMixin):
    __tablename__ = "packages"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    slug: Mapped[str] = mapped_column(String(220), unique=True, index=True)
    destination_id: Mapped[int | None] = mapped_column(ForeignKey("destinations.id"), nullable=True, index=True)
    region_id: Mapped[int | None] = mapped_column(ForeignKey("regions.id", ondelete="SET NULL"), nullable=True, index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("package_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(30), default="international")
    summary: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    duration_days: Mapped[int] = mapped_column(Integer, default=5)
    duration_nights: Mapped[int] = mapped_column(Integer, default=4)
    base_price: Mapped[int] = mapped_column(Integer, default=0)  # paise per adult (twin sharing)
    cover_image: Mapped[str] = mapped_column(String(500), default="")
    themes: Mapped[list] = mapped_column(JSON, default=list)
    suitable_for: Mapped[list] = mapped_column(JSON, default=list)
    highlights: Mapped[list] = mapped_column(JSON, default=list)
    itinerary: Mapped[list] = mapped_column(JSON, default=list)   # [{"day":1,"title":"","description":""}]
    inclusions: Mapped[list] = mapped_column(JSON, default=list)
    exclusions: Mapped[list] = mapped_column(JSON, default=list)
    departure_cities: Mapped[list] = mapped_column(JSON, default=list)
    rating: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(20), default=PackageStatus.DRAFT, index=True)
    is_trending: Mapped[bool] = mapped_column(Boolean, default=False)
    is_viral: Mapped[bool] = mapped_column(Boolean, default=False)
    is_premium_group: Mapped[bool] = mapped_column(Boolean, default=False)

    destination = relationship("Destination", back_populates="packages", lazy="joined")
    region = relationship("Region", back_populates="packages", lazy="joined")
    package_category = relationship("PackageCategory", back_populates="packages", lazy="joined")
    departures = relationship("Departure", back_populates="package", cascade="all, delete-orphan")


class Departure(Base, TimestampMixin):
    __tablename__ = "departures"
    __table_args__ = (
        Index("ix_departures_package_start", "package_id", "start_date"),
        Index("ix_departures_start_status", "start_date", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey("packages.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    city_id: Mapped[int | None] = mapped_column(ForeignKey("departure_cities.id", ondelete="SET NULL"), nullable=True, index=True)
    departure_city: Mapped[str] = mapped_column(String(80), default="Chennai")
    capacity: Mapped[int] = mapped_column(Integer, default=30)
    booked: Mapped[int] = mapped_column(Integer, default=0)
    blocked_seats: Mapped[int] = mapped_column(Integer, default=0)
    blocked_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    min_group_size: Mapped[int] = mapped_column(Integer, default=15)
    price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # in paise
    price_override: Mapped[int | None] = mapped_column(Integer, nullable=True)
    early_bird_price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # in paise
    early_bird_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    price_by_room: Mapped[dict | None] = mapped_column(JSON, default=dict, nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)  # backward compatible slug list
    transport_mode: Mapped[str] = mapped_column(String(30), default="flight")  # flight, train, bus, mixed
    flight_included: Mapped[bool] = mapped_column(Boolean, default=False)
    pickup_point: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pickup_time: Mapped[str | None] = mapped_column(String(50), nullable=True)
    tour_leader_id: Mapped[int | None] = mapped_column(ForeignKey("tour_leaders.id", ondelete="SET NULL"), nullable=True, index=True)
    internal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    sales_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")

    package = relationship("Package", back_populates="departures")
    city_rel = relationship("DepartureCity", back_populates="departures", lazy="joined")
    tour_leader = relationship("TourLeader", back_populates="departures", lazy="joined")
    holds = relationship("SeatHold", back_populates="departure", cascade="all, delete-orphan")
    waitlists = relationship("Waitlist", back_populates="departure", cascade="all, delete-orphan")
    bookings = relationship("Booking", back_populates="departure")
    tag_objects = relationship("TourTag", secondary="departure_tags", back_populates="departures")

    @property
    def seats_left(self) -> int:
        return max(self.capacity - self.booked, 0)
