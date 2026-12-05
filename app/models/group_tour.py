from datetime import date, datetime
from sqlalchemy import JSON, Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

# Join table: TourLeader <-> Language (Many-to-Many)
tour_leader_languages = Table(
    "tour_leader_languages",
    Base.metadata,
    Column("leader_id", Integer, ForeignKey("tour_leaders.id", ondelete="CASCADE"), primary_key=True),
    Column("language_id", Integer, ForeignKey("languages.id", ondelete="CASCADE"), primary_key=True),
)

# Join table: Departure <-> TourTag (Many-to-Many)
departure_tags = Table(
    "departure_tags",
    Base.metadata,
    Column("departure_id", Integer, ForeignKey("departures.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tour_tags.id", ondelete="CASCADE"), primary_key=True),
)


class Language(Base, TimestampMixin):
    __tablename__ = "languages"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(80))
    native_name: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    leaders = relationship("TourLeader", secondary=tour_leader_languages, back_populates="spoken_languages")


class DepartureCity(Base, TimestampMixin):
    __tablename__ = "departure_cities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    state: Mapped[str | None] = mapped_column(String(80), nullable=True)
    code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    departures = relationship("Departure", back_populates="city_rel")


class TourTag(Base, TimestampMixin):
    __tablename__ = "tour_tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)  # {"en": "...", "ta": "...", "hi": "..."}
    colour: Mapped[str] = mapped_column(String(30), default="#4f46e5")
    icon: Mapped[str | None] = mapped_column(String(50), nullable=True)
    show_in_filter: Mapped[bool] = mapped_column(Boolean, default=True)
    show_as_badge: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    departures = relationship("Departure", secondary=departure_tags, back_populates="tag_objects")


class TourLeader(Base, TimestampMixin):
    __tablename__ = "tour_leaders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    photo: Mapped[str | None] = mapped_column(String(500), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    experience_years: Mapped[int] = mapped_column(Integer, default=1)
    rating: Mapped[float] = mapped_column(Float, default=5.0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    languages: Mapped[list] = mapped_column(JSON, default=list)  # backward compatible e.g. ["English", "Tamil"]

    spoken_languages = relationship("Language", secondary=tour_leader_languages, back_populates="leaders")
    departures = relationship("Departure", back_populates="tour_leader")


class BadgeLabel(Base, TimestampMixin):
    __tablename__ = "badge_labels"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(50), unique=True, index=True)  # early_bird, guaranteed, few_seats, sold_out, fast_filling
    labels: Mapped[dict] = mapped_column(JSON, default=dict)  # {"en": "...", "ta": "...", "hi": "..."}
    colour: Mapped[str] = mapped_column(String(30), default="#10b981")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class SeatHold(Base, TimestampMixin):
    __tablename__ = "seat_holds"

    id: Mapped[int] = mapped_column(primary_key=True)
    departure_id: Mapped[int] = mapped_column(ForeignKey("departures.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    session_id: Mapped[str] = mapped_column(String(100), index=True)
    seats: Mapped[int] = mapped_column(Integer, default=1)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE", index=True)  # ACTIVE, CONVERTED, EXPIRED, RELEASED
    extended_count: Mapped[int] = mapped_column(Integer, default=0)

    departure = relationship("Departure", back_populates="holds")
    user = relationship("User", lazy="joined")


class Waitlist(Base, TimestampMixin):
    __tablename__ = "waitlists"

    id: Mapped[int] = mapped_column(primary_key=True)
    departure_id: Mapped[int] = mapped_column(ForeignKey("departures.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    mobile: Mapped[str] = mapped_column(String(20), index=True)
    email: Mapped[str] = mapped_column(String(255))
    seats: Mapped[int] = mapped_column(Integer, default=1)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="WAITING", index=True)  # WAITING, NOTIFIED, CONVERTED, CANCELLED
    notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    priority_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    departure = relationship("Departure", back_populates="waitlists")
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
    lead = relationship("Lead", foreign_keys=[lead_id], lazy="joined")


class NotifyRequest(Base, TimestampMixin):
    __tablename__ = "notify_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int | None] = mapped_column(ForeignKey("packages.id", ondelete="CASCADE"), nullable=True, index=True)
    destination_id: Mapped[int | None] = mapped_column(ForeignKey("destinations.id", ondelete="CASCADE"), nullable=True, index=True)
    mobile: Mapped[str] = mapped_column(String(20), index=True)
    email: Mapped[str] = mapped_column(String(255))
    month: Mapped[str | None] = mapped_column(String(20), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)

    package = relationship("Package", lazy="joined")
    destination = relationship("Destination", lazy="joined")
    lead = relationship("Lead", foreign_keys=[lead_id], lazy="joined")


class GroupRequest(Base, TimestampMixin):
    __tablename__ = "group_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    mobile: Mapped[str] = mapped_column(String(20), index=True)
    destination: Mapped[str] = mapped_column(String(120))
    people: Mapped[int] = mapped_column(Integer, default=1)
    preferred_dates: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)

    lead = relationship("Lead", foreign_keys=[lead_id], lazy="joined")


class GroupTourPageSetting(Base, TimestampMixin):
    __tablename__ = "group_tour_page_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    display: Mapped[dict] = mapped_column(JSON, default=dict)
    seo: Mapped[dict] = mapped_column(JSON, default=dict)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    change_summary: Mapped[str | None] = mapped_column(String(255), nullable=True)

    updated_by = relationship("User", lazy="joined")

